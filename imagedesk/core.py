"""Image conversion, verification and safe sorting independent of the GUI."""
from __future__ import annotations
import hashlib
import json
import os
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable
from PIL import Image, ImageOps

try:
    from pillow_heif import register_heif_opener
    register_heif_opener()
    HEIF_AVAILABLE = True
except (ImportError, OSError):
    HEIF_AVAILABLE = False

EXTENSIONS = {'.heic', '.heif', '.jpg', '.jpeg', '.png', '.webp', '.bmp', '.tif', '.tiff', '.gif'}
FORMATS = {'JPEG': '.jpg', 'PNG': '.png', 'WEBP': '.webp'}
QUALITY_PRESETS = {'Low': 30, 'Medium': 60, 'High': 85, 'Perfect': 100}

def scan_images(folder: Path, heif_only: bool = False) -> list[Path]:
    folder = Path(folder)
    if not folder.is_dir():
        raise ValueError('Choose an existing source folder.')
    extensions = {'.heic', '.heif'} if heif_only else EXTENSIONS
    return sorted((p for p in folder.iterdir() if p.is_file() and not p.is_symlink()
                   and p.suffix.lower() in extensions), key=lambda p: (p.name.casefold(), p.name))

def fingerprint(path: Path) -> dict:
    st = path.stat()
    return {'size': st.st_size, 'mtime_ns': st.st_mtime_ns}

def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()

def reserve_name(path: Path) -> Path:
    """Reserve a unique file atomically, even across simultaneous app instances."""
    for i in range(100000):
        candidate = path if i == 0 else path.with_name(f'{path.stem} ({i}){path.suffix}')
        try:
            with candidate.open('xb'):
                pass
            return candidate
        except FileExistsError:
            continue
    raise OSError('Too many files with the same name.')

def atomic_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=path.parent, prefix='.imagedesk-', suffix='.tmp')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)

def manifest_path(source: Path, output: Path, fmt: str, heif_only: bool = False) -> Path:
    key = hashlib.sha256(f'{os.path.normcase(str(source.resolve()))}|{fmt}|{heif_only}'.encode()).hexdigest()[:16]
    return output / f'.imagedesk-{key}.json'

def load_manifest(source: Path, output: Path, fmt: str, heif_only: bool = False) -> dict:
    p = manifest_path(source, output, fmt, heif_only)
    if p.exists():
        data = json.loads(p.read_text(encoding='utf-8'))
        if data.get('version') != 1 or not isinstance(data.get('records'), dict):
            raise ValueError('The conversion manifest is invalid.')
        return data
    return {'version': 1, 'source': str(source.resolve()), 'format': fmt, 'records': {}}

def open_image(path: Path) -> Image.Image:
    if path.suffix.lower() in {'.heic', '.heif'} and not HEIF_AVAILABLE:
        raise RuntimeError('HEIC support unavailable: install pillow-heif.')
    with Image.open(path) as image:
        # Preserve the primary still image; animation and HEIF auxiliary frames are not exported.
        return ImageOps.exif_transpose(image).copy()

def convert_one(source: Path, output: Path, fmt: str, quality: int, compression: int,
                keep_metadata: bool, webp_lossless: bool = False) -> tuple[Path, dict]:
    image = open_image(source)
    target = None
    try:
        options = {}
        if not keep_metadata:
            # Preserve only rendering-critical transparency information.
            image.info = {k: v for k, v in image.info.items() if k == 'transparency'}
        if keep_metadata:
            exif = image.getexif()
            if exif:
                options['exif'] = exif.tobytes()
            if image.info.get('icc_profile') and image.mode in ('RGB', 'RGBA', 'P', 'L', 'LA'):
                options['icc_profile'] = image.info['icc_profile']
        if fmt == 'JPEG':
            if image.mode in ('RGBA', 'LA', 'PA') or 'transparency' in image.info:
                rgba = image.convert('RGBA')
                flat = Image.new('RGB', rgba.size, 'white')
                flat.paste(rgba, mask=rgba.getchannel('A'))
                image.close(); rgba.close(); image = flat
            elif image.mode not in ('RGB', 'L'):
                converted = image.convert('RGB'); image.close(); image = converted
            if image.mode == 'RGB' and options.get('icc_profile'):
                # Grayscale profiles are not valid for a converted RGB image.
                if len(options['icc_profile']) >= 20 and options['icc_profile'][16:20] != b'RGB ':
                    options.pop('icc_profile')
            options.update(quality=quality, subsampling=0 if quality == 100 else -1)
        elif fmt == 'PNG':
            if image.mode not in ('1', 'L', 'LA', 'P', 'RGB', 'RGBA', 'I', 'I;16', 'I;16B'):
                converted = image.convert('RGBA' if 'A' in image.getbands() else 'RGB'); image.close(); image = converted
            options['compress_level'] = compression
        elif fmt == 'WEBP':
            if image.mode not in ('RGB', 'RGBA'):
                converted = image.convert('RGBA' if 'A' in image.getbands() or 'transparency' in image.info else 'RGB'); image.close(); image = converted
            options.update(quality=quality, lossless=webp_lossless)
        target = reserve_name(output / (source.stem + FORMATS[fmt]))
        # Write to a temporary sibling; replace only our own reserved placeholder.
        fd, temp = tempfile.mkstemp(dir=output, prefix='.imagedesk-', suffix='.tmp')
        os.close(fd)
        try:
            image.save(temp, format=fmt, **options)
            with Image.open(temp) as check:
                if check.format != fmt or check.size != image.size:
                    raise OSError('Output format or dimensions differ from expected.')
                check.verify()
            with Image.open(temp) as check:
                check.load()
            os.replace(temp, target)
        finally:
            Path(temp).unlink(missing_ok=True)
        return target, {'width': image.width, 'height': image.height, 'sha256': digest(target)}
    except BaseException:
        if target is not None:
            target.unlink(missing_ok=True)
        raise
    finally:
        image.close()

def validate_folders(source: Path, output: Path) -> None:
    if not source.is_dir() or not output.is_dir():
        raise ValueError('Choose existing source and output folders.')
    if source.resolve() == output.resolve():
        raise ValueError('Choose a different output folder to protect originals.')

def batch_convert(source: Path, output: Path, fmt: str, quality: int = 85,
                  compression: int = 6, keep_metadata: bool = True, heif_only: bool = False,
                  webp_lossless: bool = False, progress: Callable = lambda *a: None,
                  cancelled: Callable = lambda: False) -> dict:
    source, output = Path(source), Path(output)
    validate_folders(source, output)
    files = scan_images(source, heif_only)
    manifest = load_manifest(source, output, fmt, heif_only)
    mp = manifest_path(source, output, fmt, heif_only)
    summary = {'total': len(files), 'converted': 0, 'failed': 0, 'cancelled': False}
    for i, path in enumerate(files, 1):
        if cancelled():
            summary['cancelled'] = True; break
        record = {'status': 'failed', 'source': path.name}
        try:
            record['fingerprint'] = fingerprint(path)
            target, details = convert_one(path, output, fmt, quality, compression, keep_metadata, webp_lossless)
            record.update(details, status='ok', output=target.name)
            summary['converted'] += 1
            message = f'{path.name}  →  {target.name}'
        except Exception as exc:
            record['error'] = str(exc)
            summary['failed'] += 1
            message = f'FAILED  {path.name}: {exc}'
        if path.stem.lower().endswith('_live'):
            message += ' [Live Photo still]'
        manifest['records'][path.name] = record
        atomic_json(mp, manifest)
        progress(i, len(files), message)
    return summary

def copy_unique(source: Path, folder: Path) -> Path:
    dest = reserve_name(folder / source.name)
    try:
        shutil.copy2(source, dest)
    except BaseException:
        dest.unlink(missing_ok=True); raise
    return dest

def verify_batch(source: Path, output: Path, fmt: str, heif_only: bool = False,
                 recover: bool = False, progress: Callable = lambda *a: None,
                 cancelled: Callable = lambda: False) -> dict:
    source, output = Path(source), Path(output)
    validate_folders(source, output)
    files = scan_images(source, heif_only)
    manifest = load_manifest(source, output, fmt, heif_only)
    result = {'total': len(files), 'verified': 0, 'failed': 0, 'untracked': 0, 'recovered': 0, 'cancelled': False}
    for i, path in enumerate(files, 1):
        if cancelled():
            result['cancelled'] = True; break
        record = manifest['records'].get(path.name)
        try:
            if not record:
                # No manifest means provenance cannot be established. Check exact name only,
                # and never claim that an existing file is a verified conversion of this source.
                candidate = output / (path.stem + FORMATS[fmt])
                if not candidate.is_file():
                    raise ValueError('No conversion record or matching output.')
                with Image.open(candidate) as check:
                    if check.format != fmt: raise ValueError('Unexpected output format.')
                    check.verify()
                with Image.open(candidate) as check: check.load()
                result['untracked'] += 1
                progress(i, len(files), f'UNTRACKED  {path.name}: readable output, provenance unknown')
                continue
            if record.get('status') != 'ok':
                raise ValueError(record.get('error', 'Previous conversion failed.'))
            if record.get('fingerprint') != fingerprint(path):
                raise ValueError('Source changed since conversion.')
            name = record['output']
            if Path(name).name != name or '/' in name or '\\' in name:
                raise ValueError('Invalid output path in manifest.')
            candidate = output / name
            with Image.open(candidate) as check:
                if check.format != fmt or check.size != (record['width'], record['height']):
                    raise ValueError('Output format or dimensions changed.')
                check.verify()
            with Image.open(candidate) as check: check.load()
            if digest(candidate) != record['sha256']:
                raise ValueError('Output checksum changed.')
            result['verified'] += 1
            message = f'VERIFIED  {path.name}'
        except Exception as exc:
            result['failed'] += 1
            message = f'UNSUCCESSFUL  {path.name}: {exc}'
            if recover:
                try:
                    retry = output / 'Unsuccessful'; retry.mkdir(exist_ok=True)
                    saved = copy_unique(path, retry); result['recovered'] += 1
                    message += f'  [copied: {saved.name}]'
                except Exception as err:
                    message += f'  [recovery failed: {err}]'
        progress(i, len(files), message)
    return result

@dataclass
class Action:
    index: int
    source: Path
    destination: Path | None = None
    mode: str = 'skip'
    signature: dict | None = None

class SortSession:
    def __init__(self, folder: Path):
        self.files = scan_images(folder)
        self.index = 0
        self.history: list[Action] = []

    @property
    def current(self) -> Path | None:
        return self.files[self.index] if self.index < len(self.files) else None

    def skip(self) -> None:
        if self.current is not None:
            self.history.append(Action(self.index, self.current)); self.index += 1

    def sort(self, destination: Path, mode: str = 'move') -> Path:
        source = self.current
        if source is None: raise ValueError('No image remaining.')
        destination = Path(destination)
        if not destination.is_dir() or destination.resolve() == source.parent.resolve():
            raise ValueError('Choose a different, existing destination folder.')
        if mode not in ('move', 'copy'): raise ValueError('Invalid sorting mode.')
        # Copy then delete for predictable behavior on the same or different drives.
        original_signature = fingerprint(source)
        target = copy_unique(source, destination)
        try:
            signature = {**fingerprint(target), 'sha256': digest(target)}
            if fingerprint(source) != original_signature or digest(source) != signature['sha256']:
                raise ValueError('Source changed during sorting; no files moved.')
            if mode == 'move': source.unlink()
        except BaseException:
            target.unlink(missing_ok=True); raise
        self.history.append(Action(self.index, source, target, mode, signature))
        self.index += 1
        return target

    def undo(self) -> Action:
        if not self.history: raise ValueError('There is nothing to undo.')
        action = self.history[-1]
        if action.destination:
            if {**fingerprint(action.destination), 'sha256': digest(action.destination)} != action.signature:
                raise ValueError('Destination was modified; undo refused to protect your files.')
            if action.mode == 'move':
                # Exclusive creation prevents overwriting a newly created source file.
                with action.source.open('xb'): pass
                try:
                    shutil.copy2(action.destination, action.source)
                    action.destination.unlink()
                except BaseException:
                    action.source.unlink(missing_ok=True); raise
            else:
                if not action.source.is_file() or digest(action.source) != action.signature['sha256']:
                    raise ValueError('Original is missing or changed; undo refused to protect the remaining copy.')
                action.destination.unlink()
        self.index = action.index
        self.history.pop()
        return action
