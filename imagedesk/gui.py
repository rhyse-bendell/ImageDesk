"""Native Tkinter desktop UI. All Tk updates occur on the main thread."""
from __future__ import annotations
import json
import os
import queue
import threading
import tkinter as tk
from pathlib import Path
from tkinter import ttk, filedialog, messagebox
from PIL import Image, ImageTk
from . import __version__
from .core import (HEIF_AVAILABLE, QUALITY_PRESETS, SortSession, atomic_json,
                   batch_convert, verify_batch, scan_images, open_image)
from .shortcuts import MappingDialog, canonical_key, pretty_key, validate_mapping, shortcut_modified

BG = '#f3f5f8'; PANEL = '#ffffff'; INK = '#182638'; MUTED = '#5c6b7c'; ACCENT = '#176b75'; DARK = '#172b3c'
SETTINGS = Path(os.getenv('LOCALAPPDATA', str(Path.home() / '.config'))) / 'ImageDesk' / 'settings.json'
def load_settings() -> dict:
    try:
        data = json.loads(SETTINGS.read_text(encoding='utf-8'))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError): return {}

class ImageDesk(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f'ImageDesk  |  Image management')
        self.geometry('1180x790'); self.minsize(960, 720); self.configure(bg=BG)
        self.settings = load_settings()
        self.applied_source = self.settings.get('source','')
        self.source = tk.StringVar(value=self.settings.get('source',''))
        self.output = tk.StringVar(value=self.settings.get('output',''))
        self.fmt = tk.StringVar(value=self.settings.get('format','JPEG'))
        self.quality = tk.IntVar(value=self.settings.get('quality',85))
        self.preset = tk.StringVar(value='High')
        self.compression = tk.IntVar(value=self.settings.get('compression',6))
        self.heif_only = tk.BooleanVar(value=self.settings.get('heif_only', False))
        self.metadata = tk.BooleanVar(value=self.settings.get('metadata',True))
        self.recover = tk.BooleanVar(value=self.settings.get('recover',True))
        self.lossless = tk.BooleanVar(value=self.settings.get('lossless',False))
        self.sort_mode = tk.StringVar(value=self.settings.get('sort_mode','move'))
        self.mappings = self.settings.get('mappings', [{'key':'left','folder':''},{'key':'right','folder':''}])
        if not isinstance(self.mappings,list): self.mappings = []
        self.session = None; self.sort_active = False; self.busy = False; self.held_keys = set()
        self.event_queue = queue.Queue(); self.cancel = threading.Event()
        self.current_image = None; self.photo = None; self.resize_job = None; self.page = 'convert'
        self.fullscreen_canvas = None
        self._style(); self._layout(); self._sync_format(); self._quality_changed(); self._mapping_refresh()
        self.show_page('convert'); self.update_source_info()
        self.protocol('WM_DELETE_WINDOW', self.close)
        self.bind('<KeyPress>', self._hotkey, add='+')
        self.bind('<KeyRelease>', lambda e: self.held_keys.discard(e.keysym.lower()), add='+')
        self.canvas.bind('<FocusOut>', lambda e: self.held_keys.clear(), add='+')
        self.after(75, self._poll)

    def _style(self):
        s = ttk.Style(self); s.theme_use('clam')
        s.configure('.', font=('Segoe UI', 10), background=BG, foreground=INK)
        s.configure('TFrame',background=BG); s.configure('Panel.TFrame',background=PANEL)
        s.configure('TLabel',background=BG,foreground=INK)
        s.configure('Panel.TLabel',background=PANEL,foreground=INK)
        s.configure('Muted.TLabel',background=BG,foreground=MUTED)
        s.configure('PanelMuted.TLabel',background=PANEL,foreground=MUTED)
        s.configure('Heading.TLabel',background=BG,font=('Segoe UI',20,'bold'))
        s.configure('Section.TLabel',background=PANEL,font=('Segoe UI',12,'bold'))
        s.configure('TButton',padding=(10,5),background='#e6ebef',borderwidth=0)
        s.map('TButton',background=[('active','#d6dfe5'),('disabled','#edf0f3')])
        s.configure('Accent.TButton',background=ACCENT,foreground='white',font=('Segoe UI',10,'bold'))
        s.map('Accent.TButton',background=[('active','#125660'),('disabled','#a3b8bb')],foreground=[('disabled','#ffffff')])
        s.configure('TEntry',padding=4,fieldbackground=PANEL)
        s.configure('TCombobox',padding=3,fieldbackground=PANEL)
        s.configure('Panel.TCheckbutton',background=PANEL); s.configure('Panel.TRadiobutton',background=PANEL)
        s.configure('Treeview',rowheight=27,background=PANEL,fieldbackground=PANEL,foreground=INK,borderwidth=0)
        s.configure('Treeview.Heading',background='#eaf0f3',font=('Segoe UI',9,'bold'))
        s.map('Treeview',background=[('selected','#d1e6e8')],foreground=[('selected',INK)])
        s.configure('Horizontal.TProgressbar',background=ACCENT,troughcolor='#e3e9ed',borderwidth=0)

    def _layout(self):
        header = tk.Frame(self,bg=DARK,padx=24,pady=9); header.pack(fill='x')
        tk.Label(header,text='ImageDesk',font=('Segoe UI',23,'bold'),fg='white',bg=DARK).pack(side='left')
        tk.Label(header,text='LOCAL PHOTO WORKSPACE',font=('Segoe UI',10),fg='#a7c0cd',bg=DARK,padx=18).pack(side='left')
        tk.Label(header,text=f'v{__version__}',fg='#a7c0cd',bg=DARK).pack(side='right')
        body = ttk.Frame(self,padding=(20,10,20,6)); body.pack(fill='both',expand=True)
        source_panel = ttk.Frame(body,style='Panel.TFrame',padding=(12,7)); source_panel.pack(fill='x')
        ttk.Label(source_panel,text='SOURCE FOLDER',style='PanelMuted.TLabel',font=('Segoe UI',9,'bold')).grid(row=0,column=0,sticky='w')
        self.source_entry = ttk.Entry(source_panel,textvariable=self.source); self.source_entry.grid(row=1,column=0,sticky='ew',pady=(4,0))
        self.source_entry.bind('<Return>',lambda e:self.apply_source())
        self.source_button = ttk.Button(source_panel,text='Browse…',command=self.browse_source); self.source_button.grid(row=1,column=1,padx=(8,0),pady=(4,0))
        self.refresh_button = ttk.Button(source_panel,text='Refresh',command=self.apply_source); self.refresh_button.grid(row=1,column=2,padx=(8,0),pady=(4,0))
        self.source_info=ttk.Label(source_panel,text='Choose a folder to begin.',style='PanelMuted.TLabel'); self.source_info.grid(row=0,column=1,columnspan=2,sticky='e')
        source_panel.columnconfigure(0,weight=1)
        nav=ttk.Frame(body); nav.pack(fill='x',pady=(9,5))
        self.convert_tab=ttk.Button(nav,text='01   Convert images',command=lambda:self.show_page('convert')); self.convert_tab.pack(side='left')
        self.sort_tab=ttk.Button(nav,text='02   Sort images',command=lambda:self.show_page('sort')); self.sort_tab.pack(side='left',padx=7)
        ttk.Label(nav,text='Files stay on your computer',style='Muted.TLabel').pack(side='right')
        self.content=ttk.Frame(body); self.content.pack(fill='both',expand=True)
        self.convert_frame=ttk.Frame(self.content); self.sort_frame=ttk.Frame(self.content)
        self._build_convert(); self._build_sort()
        self.bottom_status=tk.StringVar(value='Ready' if HEIF_AVAILABLE else 'HEIC decoder not installed — install pillow-heif for HEIC/HEIF support.')
        status=ttk.Frame(self,padding=(20,2,20,5)); status.pack(side='bottom',fill='x',before=body)
        ttk.Label(status,textvariable=self.bottom_status,style='Muted.TLabel').pack(side='left')

    def show_page(self,page):
        if self.busy and page != self.page:
            return
        self.page=page; self.convert_frame.pack_forget(); self.sort_frame.pack_forget()
        self.convert_tab.configure(style='Accent.TButton' if page=='convert' else 'TButton')
        self.sort_tab.configure(style='Accent.TButton' if page=='sort' else 'TButton')
        (self.convert_frame if page=='convert' else self.sort_frame).pack(fill='both',expand=True)
        if page=='sort': self.after_idle(self._draw_preview)

    def _build_convert(self):
        f=self.convert_frame
        ttk.Label(f,text='Batch conversion',style='Heading.TLabel').pack(anchor='w')
        ttk.Label(f,text='Convert a folder of images without modifying the originals.',style='Muted.TLabel').pack(anchor='w',pady=(0,6))
        grid=ttk.Frame(f); grid.pack(fill='both',expand=True)
        grid.columnconfigure(0,weight=1,minsize=355); grid.columnconfigure(1,weight=2); grid.rowconfigure(0,weight=1)
        options=ttk.Frame(grid,style='Panel.TFrame',padding=12); options.grid(row=0,column=0,sticky='nsew',padx=(0,10))
        ttk.Label(options,text='Conversion settings',style='Section.TLabel').pack(anchor='w',pady=(0,8))
        ttk.Label(options,text='Output folder',style='Panel.TLabel').pack(anchor='w')
        line=ttk.Frame(options,style='Panel.TFrame'); line.pack(fill='x',pady=(4,9))
        self.output_entry=ttk.Entry(line,textvariable=self.output); self.output_entry.pack(side='left',fill='x',expand=True)
        self.output_button=ttk.Button(line,text='Browse…',command=lambda:self.browse(self.output,'Select conversion output folder')); self.output_button.pack(side='left',padx=(6,0))
        line=ttk.Frame(options,style='Panel.TFrame'); line.pack(fill='x')
        ttk.Label(line,text='Target format',style='Panel.TLabel').pack(side='left')
        self.format_box=ttk.Combobox(line,textvariable=self.fmt,values=['JPEG','PNG','WEBP'],state='readonly',width=12); self.format_box.pack(side='right'); self.format_box.bind('<<ComboboxSelected>>',lambda e:self._sync_format())
        self.quality_frame=ttk.Frame(options,style='Panel.TFrame'); self.quality_frame.pack(fill='x',pady=(9,0))
        row=ttk.Frame(self.quality_frame,style='Panel.TFrame'); row.pack(fill='x')
        ttk.Label(row,text='Quality',style='Panel.TLabel').pack(side='left')
        self.preset_box=ttk.Combobox(row,textvariable=self.preset,values=['Low','Medium','High','Perfect','Custom'],state='readonly',width=12); self.preset_box.pack(side='right'); self.preset_box.bind('<<ComboboxSelected>>',self._preset_changed)
        row=ttk.Frame(self.quality_frame,style='Panel.TFrame'); row.pack(fill='x',pady=(5,0))
        self.quality_scale=ttk.Scale(row,from_=1,to=100,orient='horizontal',command=self._quality_slider); self.quality_scale.pack(side='left',fill='x',expand=True); self.quality_scale.set(self.quality.get())
        self.quality_value=ttk.Label(row,text='',style='Panel.TLabel',width=5); self.quality_value.pack(side='right',padx=(5,0))
        self.png_frame=ttk.Frame(options,style='Panel.TFrame')
        row=ttk.Frame(self.png_frame,style='Panel.TFrame'); row.pack(fill='x')
        ttk.Label(row,text='PNG compression (0–9)',style='Panel.TLabel').pack(side='left')
        self.png_spin=ttk.Spinbox(row,from_=0,to=9,textvariable=self.compression,width=5); self.png_spin.pack(side='right')
        ttk.Label(self.png_frame,text='PNG is lossless at every compression level.',style='PanelMuted.TLabel',wraplength=300).pack(anchor='w',pady=(3,0))
        self.lossless_check=ttk.Checkbutton(options,text='Lossless WebP',variable=self.lossless,style='Panel.TCheckbutton')
        self.format_help=ttk.Label(options,text='',style='PanelMuted.TLabel',wraplength=300); self.format_help.pack(anchor='w',pady=(3,5))
        self.heif_check=ttk.Checkbutton(options,text='Only convert HEIC / HEIF files',variable=self.heif_only,style='Panel.TCheckbutton'); self.heif_check.pack(anchor='w',pady=2)
        self.metadata_check=ttk.Checkbutton(options,text='Preserve EXIF / color profile when supported',variable=self.metadata,style='Panel.TCheckbutton'); self.metadata_check.pack(anchor='w',pady=2)
        self.recover_check=ttk.Checkbutton(options,text='Copy failed originals into Unsuccessful',variable=self.recover,style='Panel.TCheckbutton'); self.recover_check.pack(anchor='w',pady=2)
        ttk.Separator(options).pack(fill='x',pady=10)
        self.run_button=ttk.Button(options,text='Convert & verify',style='Accent.TButton',command=lambda:self.start_job(False)); self.run_button.pack(fill='x')
        row=ttk.Frame(options,style='Panel.TFrame'); row.pack(fill='x',pady=(6,0))
        self.verify_button=ttk.Button(row,text='Verify only',command=lambda:self.start_job(True)); self.verify_button.pack(side='left',fill='x',expand=True)
        self.cancel_button=ttk.Button(row,text='Cancel',state='disabled',command=self.cancel.set); self.cancel_button.pack(side='left',padx=(6,0))
        right=ttk.Frame(grid,style='Panel.TFrame',padding=15); right.grid(row=0,column=1,sticky='nsew')
        ttk.Label(right,text='Activity & verification',style='Section.TLabel').pack(anchor='w')
        self.job_status=tk.StringVar(value='Waiting for a conversion or verification job.'); ttk.Label(right,textvariable=self.job_status,style='PanelMuted.TLabel',wraplength=540).pack(anchor='w',pady=(4,8))
        self.progress=ttk.Progressbar(right,mode='determinate',maximum=100); self.progress.pack(fill='x',pady=(0,10))
        lf=ttk.Frame(right,style='Panel.TFrame'); lf.pack(fill='both',expand=True)
        self.log=tk.Text(lf,wrap='word',font=('Consolas',10),bg='#f7f9fb',fg=INK,relief='flat',padx=10,pady=10,state='disabled',height=5)
        sb=ttk.Scrollbar(lf,command=self.log.yview); self.log.configure(yscrollcommand=sb.set); sb.pack(side='right',fill='y'); self.log.pack(side='left',fill='both',expand=True)
        row=ttk.Frame(right,style='Panel.TFrame'); row.pack(fill='x',pady=(8,0))
        ttk.Button(row,text='Save log…',command=self.save_log).pack(side='left'); ttk.Button(row,text='Open output folder',command=self.open_output).pack(side='right')
        self.job_controls=[self.source_entry,self.source_button,self.refresh_button,self.output_entry,self.output_button,self.format_box,self.preset_box,self.quality_scale,self.png_spin,self.lossless_check,self.heif_check,self.metadata_check,self.recover_check,self.run_button,self.verify_button,self.sort_tab]

    def _quality_slider(self,value):
        self.quality.set(round(float(value)))
        if hasattr(self,'quality_value'): self._quality_changed()
    def _quality_changed(self):
        q=self.quality.get(); self.quality_value.configure(text=str(q)); self.preset.set(next((k for k,v in QUALITY_PRESETS.items() if v==q),'Custom'))
    def _preset_changed(self,event=None):
        if self.preset.get() in QUALITY_PRESETS: self.quality_scale.set(QUALITY_PRESETS[self.preset.get()]); self._quality_changed()
    def _sync_format(self):
        fmt=self.fmt.get(); self.quality_frame.pack_forget(); self.png_frame.pack_forget(); self.lossless_check.pack_forget()
        if fmt=='PNG': self.png_frame.pack(fill='x',before=self.format_help,pady=(9,0))
        else: self.quality_frame.pack(fill='x',before=self.format_help,pady=(9,0))
        if fmt=='WEBP': self.lossless_check.pack(anchor='w',before=self.format_help,pady=(4,0))
        self.format_help.configure(text={'JPEG':'Small files; transparency becomes white. Perfect is high-quality but not lossless.','PNG':'Preserves transparency and decoded pixels without lossy compression.','WEBP':'Supports transparency; choose lossy or lossless encoding.'}.get(fmt,''))

    def browse(self,var,title):
        old=var.get(); path=filedialog.askdirectory(title=title,initialdir=old if Path(old).is_dir() and old else None,parent=self)
        if path: var.set(path); self.save_settings(); return True
        return False
    def browse_source(self):
        old=self.source.get()
        if self.browse(self.source,'Select source image folder'):
            if not self.apply_source(): self.source.set(old); self.save_settings()
    def apply_source(self):
        if self.busy: return False
        if self.session and self.session.history and not messagebox.askyesno('Reset sorting session?','Changing or refreshing the source resets the current undo history. Files already sorted remain in their destinations.',parent=self):
            self.source.set(self.applied_source); return False
        self.applied_source=self.source.get(); self.session=None; self.sort_active=False; self._clear_preview(); self.update_source_info(); self.save_settings(); return True
    def update_source_info(self):
        try:
            if not self.source.get().strip(): raise ValueError()
            files=scan_images(Path(self.source.get())); self.source_info.configure(text=f'{len(files):,} images • top-level files only')
        except (OSError,ValueError): self.source_info.configure(text='Choose an existing folder')
    def _paths(self):
        if not self.source.get().strip() or not self.output.get().strip(): raise ValueError('Choose both source and output folders.')
        source=Path(self.source.get()).resolve(); output=Path(self.output.get()).resolve()
        if not source.is_dir() or not output.is_dir() or source==output: raise ValueError('Choose different, existing source and output folders.')
        return source,output
    def _log(self,message):
        self.log.configure(state='normal'); self.log.insert('end',message+'\n'); self.log.see('end'); self.log.configure(state='disabled')
    def save_log(self):
        path=filedialog.asksaveasfilename(parent=self,defaultextension='.txt',filetypes=[('Text log','*.txt')],initialfile='ImageDesk-log.txt')
        if path:
            try: Path(path).write_text(self.log.get('1.0','end-1c'),encoding='utf-8')
            except OSError as e: messagebox.showerror('Save log',str(e),parent=self)
    def open_output(self):
        try:
            if not self.output.get() or not Path(self.output.get()).is_dir(): raise ValueError('Select an existing output folder.')
            if os.name=='nt': os.startfile(self.output.get())
            else: import subprocess; subprocess.Popen(['xdg-open',self.output.get()])
        except Exception as e: messagebox.showerror('Open folder',str(e),parent=self)
    def start_job(self,verify_only):
        if self.busy: return
        try:
            source,output=self._paths(); fmt=self.fmt.get(); q=self.quality.get(); compression=self.compression.get()
            if not 0<=compression<=9: raise ValueError('PNG compression must be between 0 and 9.')
            heif=self.heif_only.get(); metadata=self.metadata.get(); recover=self.recover.get(); lossless=self.lossless.get()
            if not scan_images(source,heif): raise ValueError('No matching images found.')
        except Exception as e: messagebox.showerror('Check settings',str(e),parent=self); return
        self.save_settings(); self.cancel.clear(); self.busy=True; self.progress['value']=0
        for w in self.job_controls: w.configure(state='disabled')
        self.cancel_button.configure(state='normal'); self.job_status.set('Verifying images…' if verify_only else 'Converting images…')
        self._log(f'\n--- {"Verify" if verify_only else "Convert"} | {fmt} | {source} → {output} ---')
        def worker():
            try:
                def report(i,n,msg): self.event_queue.put(('progress',i,n,msg))
                if not verify_only:
                    summary=batch_convert(source,output,fmt,q,compression,metadata,heif,lossless,report,self.cancel.is_set)
                    self.event_queue.put(('message',f'Conversion: {summary["converted"]} converted, {summary["failed"]} failed, {summary["total"]} source images.'))
                    if self.cancel.is_set(): self.event_queue.put(('done','Conversion cancelled. Completed outputs retained.')); return
                    self.event_queue.put(('phase','Verifying completed outputs…'))
                result=verify_batch(source,output,fmt,heif,recover,report,self.cancel.is_set)
                self.event_queue.put(('message',f'Verification: {result["verified"]} verified, {result["failed"]} unsuccessful, {result["untracked"]} untracked, {result["recovered"]} copied for recovery.'))
                self.event_queue.put(('done',f'{result["verified"]} verified  •  {result["failed"]} unsuccessful  •  {result["untracked"]} untracked' + ('  •  Cancelled' if result['cancelled'] else '')))
            except Exception as e: self.event_queue.put(('error',str(e)))
        threading.Thread(target=worker,daemon=True).start()
    def _poll(self):
        try:
            for _ in range(200):
                event=self.event_queue.get_nowait(); kind=event[0]
                if kind=='progress':
                    _,i,n,msg=event; self.progress['value']=100*i/max(1,n); self._log(msg)
                elif kind=='message': self._log(event[1])
                elif kind=='phase': self.job_status.set(event[1]); self.progress['value']=0
                elif kind in ('done','error'):
                    self.busy=False; self.job_status.set(event[1]); self.bottom_status.set(event[1]); self._log(event[1])
                    for w in self.job_controls: w.configure(state='readonly' if w in (self.format_box,self.preset_box) else 'normal')
                    self.cancel_button.configure(state='disabled')
                    if kind=='error': messagebox.showerror('Conversion error',event[1],parent=self)
        except queue.Empty: pass
        self.after(75,self._poll)

    def _build_sort(self):
        f=self.sort_frame
        top=ttk.Frame(f); top.pack(fill='x')
        ttk.Label(top,text='Visual sorting',style='Heading.TLabel').pack(side='left')
        self.sort_count=tk.StringVar(value='No active session'); ttk.Label(top,textvariable=self.sort_count,style='Muted.TLabel').pack(side='right')
        ttk.Label(f,text='Assign folders to keys, then press a key to file the current image and advance.',style='Muted.TLabel').pack(anchor='w',pady=(0,9))
        grid=ttk.Frame(f); grid.pack(fill='both',expand=True); grid.columnconfigure(0,weight=3); grid.columnconfigure(1,weight=1,minsize=300); grid.rowconfigure(0,weight=1)
        left=ttk.Frame(grid,style='Panel.TFrame',padding=10); left.grid(row=0,column=0,sticky='nsew',padx=(0,10))
        self.file_label=ttk.Label(left,text='No image selected',style='Section.TLabel'); self.file_label.pack(anchor='w')
        self.file_detail=ttk.Label(left,text='Start a sorting session to preview images.',style='PanelMuted.TLabel'); self.file_detail.pack(anchor='w',pady=(3,7))
        self.canvas=tk.Canvas(left,bg='#202b36',highlightthickness=0,takefocus=True,width=400,height=120); self.canvas.pack(fill='both',expand=True); self.canvas.bind('<Configure>',self._resize); self.canvas.bind('<Button-1>',lambda e:self.canvas.focus_set())
        self.preview_hint=tk.StringVar(value='Space  Skip    •    Backspace  Undo    •    Esc  Pause')
        ttk.Label(left,textvariable=self.preview_hint,style='PanelMuted.TLabel',wraplength=650).pack(anchor='w',pady=(6,0))
        actions=ttk.Frame(left,style='Panel.TFrame'); actions.pack(fill='x',pady=(6,0))
        ttk.Button(actions,text='Skip  [Space]',command=self.skip).pack(side='left'); ttk.Button(actions,text='Undo  [Backspace]',command=self.undo).pack(side='left',padx=6)
        self.fullscreen_button=ttk.Button(actions,text='Full screen',command=self.enter_fullscreen,style='Accent.TButton'); self.fullscreen_button.pack(side='right')
        self.pause_button=ttk.Button(actions,text='Pause hotkeys',command=self.pause); self.pause_button.pack(side='right',padx=(0,6))
        right=ttk.Frame(grid,style='Panel.TFrame',padding=12); right.grid(row=0,column=1,sticky='nsew')
        ttk.Label(right,text='Destinations & shortcuts',style='Section.TLabel').pack(anchor='w')
        ttk.Label(right,text='Choose any number of destination folders.',style='PanelMuted.TLabel',wraplength=280).pack(anchor='w',pady=(3,8))
        tf=ttk.Frame(right,style='Panel.TFrame'); tf.pack(fill='both',expand=True)
        self.tree=ttk.Treeview(tf,columns=('key','folder'),show='headings',selectmode='browse',height=3)
        self.tree.heading('key',text='Key'); self.tree.heading('folder',text='Destination'); self.tree.column('key',width=74,stretch=False); self.tree.column('folder',width=185,stretch=True)
        scroll=ttk.Scrollbar(tf,command=self.tree.yview); self.tree.configure(yscrollcommand=scroll.set); scroll.pack(side='right',fill='y'); self.tree.pack(side='left',fill='both',expand=True)
        self.tree.bind('<Double-1>',lambda e:self.edit_mapping())
        self.tree.bind('<<TreeviewSelect>>',lambda e:self._show_mapping_path())
        row=ttk.Frame(right,style='Panel.TFrame'); row.pack(fill='x',pady=(6,6))
        ttk.Button(row,text='+ Add',command=self.add_mapping).pack(side='left'); ttk.Button(row,text='Edit',command=self.edit_mapping).pack(side='left',padx=4); ttk.Button(row,text='Remove',command=self.remove_mapping).pack(side='left')
        self.mapping_path=tk.StringVar(value='Select a destination to see its full path.')
        ttk.Label(right,textvariable=self.mapping_path,style='PanelMuted.TLabel',wraplength=270).pack(anchor='w',pady=(0,5))
        ttk.Button(right,text='Change folder…',command=self.change_mapping_folder).pack(fill='x',pady=(0,5))
        ttk.Button(right,text='Sort to selected destination',command=self.sort_selected).pack(fill='x',pady=(0,8))
        ttk.Separator(right).pack(fill='x',pady=(0,8))
        ttk.Label(right,text='File operation',style='Panel.TLabel').pack(anchor='w')
        ttk.Radiobutton(right,text='Move originals',variable=self.sort_mode,value='move',style='Panel.TRadiobutton',command=self.save_settings).pack(anchor='w')
        ttk.Radiobutton(right,text='Copy (keep originals)',variable=self.sort_mode,value='copy',style='Panel.TRadiobutton',command=self.save_settings).pack(anchor='w')
        self.start_button=ttk.Button(right,text='Start sorting',command=self.start_sort,style='Accent.TButton'); self.start_button.pack(fill='x',pady=(10,4))
        ttk.Button(right,text='Restart session',command=lambda:self.start_sort(restart=True)).pack(fill='x')
        ttk.Label(right,text='Existing files are never overwritten.',style='PanelMuted.TLabel',wraplength=270).pack(anchor='w',pady=(6,0))
    def _mapping_refresh(self, select=None):
        self.tree.delete(*self.tree.get_children())
        for i,m in enumerate(self.mappings):
            self.tree.insert('','end',iid=str(i),values=(pretty_key(m['key']),Path(m['folder']).name or m['folder'] if m['folder'] else '(choose folder)'))
        if select is not None and self.tree.exists(str(select)):
            self.tree.selection_set(str(select)); self.tree.focus(str(select)); self.tree.see(str(select))
        self._show_mapping_path(); self._hint()
    def _show_mapping_path(self):
        i=self._selected_index()
        self.mapping_path.set(self.mappings[i]['folder'] or '(choose folder)' if i is not None else 'Select a destination to see its full path.')
    def _hint(self):
        if not hasattr(self,'preview_hint'): return
        pairs=[f'{pretty_key(m["key"])}  {Path(m["folder"]).name or m["folder"]}' for m in self.mappings if m['folder']]
        self.preview_hint.set('   •   '.join(pairs[:4]+(['More shortcuts in destination list'] if len(pairs)>4 else [])+['Space  Skip','Backspace  Undo','Esc  Pause']))
    def _selected_index(self):
        selected=self.tree.selection(); return int(selected[0]) if selected else None
    def _edit_dialog(self,index=None):
        old=self.mappings[index] if index is not None else {'key':'','folder':''}
        others={m['key'] for i,m in enumerate(self.mappings) if i!=index}
        dialog=MappingDialog(self,old,self.source.get(),others)
        self.wait_window(dialog)
        if dialog.result is None:return
        if index is None:
            index=len(self.mappings); self.mappings.append(dialog.result)
        else:self.mappings[index]=dialog.result
        self._mapping_refresh(select=index); self.save_settings()
    def change_mapping_folder(self):
        i=self._selected_index()
        if i is None:
            messagebox.showinfo('Change folder','Select a destination first.',parent=self);return
        old=self.mappings[i]; current=old['folder']; source=self.source.get()
        initial=current if current and Path(current).is_dir() else source
        folder=filedialog.askdirectory(parent=self,title=f'Choose destination for {pretty_key(old["key"])}',initialdir=initial if initial and Path(initial).is_dir() else None,mustexist=True)
        if not folder:return
        try:
            record=validate_mapping(old['key'],folder,source,{m['key'] for j,m in enumerate(self.mappings) if j!=i})
        except (ValueError,OSError,RuntimeError) as exc:
            messagebox.showerror('Destination',str(exc),parent=self);return
        self.mappings[i]=record; self._mapping_refresh(select=i); self.save_settings()
    def add_mapping(self): self._edit_dialog()
    def edit_mapping(self):
        i=self._selected_index()
        if i is None: messagebox.showinfo('Edit destination','Select a destination first.',parent=self)
        else:self._edit_dialog(i)
    def remove_mapping(self):
        i=self._selected_index()
        if i is not None: self.mappings.pop(i); self._mapping_refresh(); self.save_settings()
    def start_sort(self,restart=False):
        if self.busy:return
        if self.session and not restart:
            self.sort_active=True; self.canvas.focus_set(); self.pause_button.configure(text='Pause hotkeys'); self.bottom_status.set('Sorting hotkeys active'); return
        if self.session and self.session.history and not messagebox.askyesno('Restart sorting?','Restarting clears undo history. Existing sorted files are not moved back.',parent=self):return
        try:
            if not self.source.get().strip(): raise ValueError('Choose a source folder.')
            if not any(m['folder'] for m in self.mappings): raise ValueError('Configure at least one destination folder.')
            source=Path(self.source.get()).resolve()
            for m in self.mappings:
                if m['folder'] and (not Path(m['folder']).is_dir() or Path(m['folder']).resolve()==source): raise ValueError(f'Invalid destination for {pretty_key(m["key"])}.')
            session=SortSession(source)
            if not session.files: raise ValueError('No supported images found in the source folder.')
            self.applied_source=self.source.get(); self.session=session; self.sort_active=True; self.start_button.configure(text='Focus image preview'); self.pause_button.configure(text='Pause hotkeys'); self.save_settings(); self._load_preview(); self.canvas.focus_set(); self.bottom_status.set('Sorting hotkeys active')
        except Exception as e: messagebox.showerror('Start sorting',str(e),parent=self)
    def pause(self):
        if not self.session:return
        self.sort_active=not self.sort_active
        self.pause_button.configure(text='Pause hotkeys' if self.sort_active else 'Resume hotkeys'); self.bottom_status.set('Sorting hotkeys active' if self.sort_active else 'Sorting hotkeys paused')
        if self.sort_active:self.canvas.focus_set()
    def _active_canvas(self):
        return self.fullscreen_canvas if self.fullscreen_canvas is not None else self.canvas

    def enter_fullscreen(self):
        """Use the same session and hotkeys, with a photo-only overlay on the root."""
        if self.busy or self.page != 'sort' or self.fullscreen_canvas is not None:
            return
        if self.session is None:
            self.start_sort()
        if self.session is None:
            return
        self.sort_active = True
        self.held_keys.clear()
        self.pause_button.configure(text='Pause hotkeys')
        self.fullscreen_canvas = tk.Canvas(self, bg='black', highlightthickness=0,
                                           takefocus=True, cursor='none')
        canvas = self.fullscreen_canvas
        canvas.bind('<Configure>', self._resize)
        canvas.bind('<Button-1>', lambda e: canvas.focus_set())
        canvas.bind('<Tab>', lambda e: 'break')
        canvas.bind('<Shift-Tab>', lambda e: 'break')
        canvas.bind('<FocusOut>', lambda e: self.held_keys.clear(), add='+')
        canvas.place(x=0, y=0, relwidth=1, relheight=1)
        tk.Misc.tkraise(canvas)
        self._pre_fullscreen_state = self.state()
        self.attributes('-fullscreen', True)
        canvas.focus_set()
        self.after_idle(self._draw_preview)
        self.bottom_status.set('Fullscreen sorting active — Escape to return')

    def exit_fullscreen(self):
        if self.fullscreen_canvas is None:
            return
        canvas = self.fullscreen_canvas
        self.fullscreen_canvas = None
        canvas.destroy()
        self.attributes('-fullscreen', False)
        if self._pre_fullscreen_state == 'zoomed':
            self.state('zoomed')
        # Back in setup, require deliberate resume before destructive hotkeys.
        self.sort_active = False
        self.held_keys.clear()
        self.pause_button.configure(text='Resume hotkeys')
        self.bottom_status.set('Sorting paused — resume or enter full screen again')
        self.canvas.focus_set()
        self.after_idle(self._draw_preview)

    def _clear_preview(self):
        if self.current_image is not None:self.current_image.close()
        self.current_image=None; self.photo=None; self.file_label.configure(text='No image selected'); self.file_detail.configure(text='Start a sorting session to preview images.'); self.sort_count.set('No active session'); self.start_button.configure(text='Start sorting'); self._draw_preview()
    def _load_preview(self):
        if self.current_image is not None:self.current_image.close()
        self.current_image=None; self.photo=None; session=self.session
        if session is None:self._clear_preview();return
        path=session.current; self.sort_count.set(f'{session.index:,} of {len(session.files):,} reviewed  •  {len(session.files)-session.index:,} remaining')
        if path is None:
            self.file_label.configure(text='Sorting complete'); self.file_detail.configure(text='All images reviewed. Undo is still available.'); self._draw_preview();return
        self.file_label.configure(text=path.name)
        try:
            im=open_image(path); w,h=im.size; self.current_image=im; self.file_detail.configure(text=f'{w:,} × {h:,} pixels  •  {path.stat().st_size/1024/1024:.2f} MB  •  {session.index+1} / {len(session.files)}')
        except Exception as e:self.file_detail.configure(text=f'Preview unavailable: {e}')
        self._draw_preview()
    def _resize(self,event):
        if self.resize_job is not None:self.after_cancel(self.resize_job)
        self.resize_job=self.after(80,self._draw_preview)
    def _draw_preview(self):
        if self.resize_job is not None:
            self.after_cancel(self.resize_job)
            self.resize_job=None
        canvas=self._active_canvas(); canvas.delete('all')
        w=max(1,canvas.winfo_width()); h=max(1,canvas.winfo_height())
        fullscreen=self.fullscreen_canvas is not None
        if self.current_image is None:
            self.photo=None
            text='Session complete' if self.session and not self.session.current else ('Preview unavailable' if self.session else 'IMAGE PREVIEW')
            if fullscreen: text += '\nEsc to return · Backspace to undo'
            canvas.create_text(w/2,h/2,text=text,fill='#a8bac9',font=('Segoe UI',15),justify='center'); return
        # Fit the complete oriented image; fullscreen may upscale smaller photos.
        padding=0 if fullscreen else 12
        iw,ih=self.current_image.size
        scale=min(max(1,w-padding)/iw,max(1,h-padding)/ih)
        if not fullscreen: scale=min(1,scale)
        size=(max(1,round(iw*scale)),max(1,round(ih*scale)))
        with self.current_image.resize(size,Image.Resampling.LANCZOS) as im:
            self.photo=ImageTk.PhotoImage(im,master=canvas)
        canvas.create_image(w/2,h/2,image=self.photo,anchor='center')
    def _sort_to(self,m):
        if not self.session or self.session.current is None:return
        if not m['folder']: messagebox.showinfo('Destination','Assign a folder to this shortcut first.',parent=self);self._active_canvas().focus_set();return
        # Do not silently continue a session after the shared source field was edited.
        if Path(self.source.get()).resolve()!=self.session.files[0].parent.resolve(): messagebox.showwarning('Source changed','Refresh the source folder and restart the session.',parent=self);self._active_canvas().focus_set();return
        try:
            target=self.session.sort(Path(m['folder']),self.sort_mode.get()); self.bottom_status.set(f'{self.sort_mode.get().capitalize()} → {target.name}  |  {target.parent.name}'); self._load_preview(); self.update_source_info(); self._active_canvas().focus_set()
        except Exception as e:messagebox.showerror('Sort failed',str(e),parent=self);self._active_canvas().focus_set()
    def sort_selected(self):
        i=self._selected_index()
        if i is not None:self._sort_to(self.mappings[i])
    def skip(self):
        if self.session and self.session.current:self.session.skip(); self._load_preview(); self._active_canvas().focus_set(); self.bottom_status.set('Skipped — original left in place')
    def undo(self):
        if not self.session or not self.session.history:return
        try:
            action=self.session.undo(); self._load_preview(); self.update_source_info(); self.bottom_status.set(f'Undid {action.mode}: {action.source.name}'); self._active_canvas().focus_set()
        except Exception as e:messagebox.showerror('Undo failed',str(e),parent=self);self._active_canvas().focus_set()
    def _hotkey(self,event):
        if self.page!='sort' or not self.session or self.busy:return
        # Never sort while typing, selecting destinations, or using a dialog.
        if self.focus_get()!=self._active_canvas():return
        if self.fullscreen_canvas is not None and event.keysym.lower()=='escape':
            self.exit_fullscreen();return 'break'
        if not self.sort_active:return
        if shortcut_modified(event.state, self.tk.call('tk', 'windowingsystem')):return
        key=event.keysym.lower()
        if key in self.held_keys:return 'break'
        self.held_keys.add(key)
        if key=='escape':self.pause();return 'break'
        if key=='space':self.skip();return 'break'
        if key=='backspace':self.undo();return 'break'
        for m in self.mappings:
            if m['key']==key:self._sort_to(m);return 'break'
    def save_settings(self):
        try:
            atomic_json(SETTINGS,{'source':self.source.get(),'output':self.output.get(),'format':self.fmt.get(),'quality':self.quality.get(),'compression':self.compression.get(),'heif_only':self.heif_only.get(),'metadata':self.metadata.get(),'recover':self.recover.get(),'lossless':self.lossless.get(),'sort_mode':self.sort_mode.get(),'mappings':self.mappings})
        except (OSError,tk.TclError):pass
    def close(self):
        if self.busy:
            messagebox.showinfo('Job running','Cancel the operation and wait for the current file to finish before closing.',parent=self);return
        self.save_settings(); self.destroy()

def main():
    ImageDesk().mainloop()
