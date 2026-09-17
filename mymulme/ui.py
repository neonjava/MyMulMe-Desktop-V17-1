from __future__ import annotations
import sys
import threading
import time
import math
from pathlib import Path
from PIL import Image
from PyQt6.QtCore import Qt, QSize, QObject, pyqtSignal, QThread, QRectF
from PyQt6.QtGui import QIcon, QPixmap, QPainter, QPen, QColor, QBrush
from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QPushButton,
    QFileDialog, QListWidget, QListWidgetItem, QLabel, QLineEdit, QTextEdit,
    QMessageBox, QProgressBar, QComboBox, QDoubleSpinBox, QSpinBox, QSplitter,
    QGroupBox, QFormLayout, QCheckBox, QDialog, QDialogButtonBox, QTableWidget,
    QTableWidgetItem, QHeaderView
)
from .config import APP_VERSION, DATA_DIR, DB_PATH, THUMB_DIR
from .db import DB
from .diagnostics import collect_diagnostics
from .logging_config import LOGGER, friendly_exception
from .models import JinaService, InsightFaceService
from .search import SearchEngine

IMG_EXTS={'.jpg','.jpeg','.png','.webp','.bmp','.tif','.tiff'}
THUMB_DIR.mkdir(parents=True, exist_ok=True)

class IndexMap(QWidget):
    """Compact connected-node view of the current indexing run."""
    def __init__(self):
        super().__init__(); self.done=0; self.total=0; self.setMinimumHeight(125)
    def set_progress(self,done,total):
        self.done=max(0,done); self.total=max(0,total); self.update()
    def paintEvent(self,event):
        p=QPainter(self); p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(),QColor('#151b26'))
        count=min(48,max(1,self.total)); completed=round(count*self.done/max(1,self.total))
        points=[]
        for i in range(count):
            col=i%12; row=i//12
            x=18+col*(max(20,(self.width()-36)/11)); y=20+row*27
            points.append((x,y))
        p.setPen(QPen(QColor('#35516a'),1))
        for i in range(1,len(points)):
            p.drawLine(int(points[i-1][0]),int(points[i-1][1]),int(points[i][0]),int(points[i][1]))
            if i>=12: p.drawLine(int(points[i-12][0]),int(points[i-12][1]),int(points[i][0]),int(points[i][1]))
        for i,(x,y) in enumerate(points):
            color=QColor('#37d996') if i<completed else QColor('#348bd4') if i==completed else QColor('#526171')
            radius=6 if i==completed else 4
            p.setPen(QPen(color.lighter(140),1)); p.setBrush(QBrush(color)); p.drawEllipse(QRectF(x-radius,y-radius,radius*2,radius*2))
        p.setPen(QColor('#dce8f3')); pct=100*self.done/max(1,self.total)
        p.drawText(10,self.height()-8,f'{self.done:,} / {self.total:,}  ({pct:.1f}%)')

class Worker(QObject):
    progress=pyqtSignal(int,int,str)
    done=pyqtSignal(object)
    error=pyqtSignal(str,str)
    def __init__(self, fn, *args, **kwargs):
        super().__init__(); self.fn=fn; self.args=args; self.kwargs=kwargs
        self.cancel_event=threading.Event()
    def cancel(self):
        self.cancel_event.set()
    def run(self):
        try:
            self.done.emit(
                self.fn(self.progress.emit,self.cancel_event,*self.args,**self.kwargs)
            )
        except Exception as exc:
            LOGGER.exception("Background operation failed")
            title,message=friendly_exception(exc)
            self.error.emit(title,message)

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f'MyMulMe Desktop V{APP_VERSION} — Semantic + Face + Human Tags')
        self.resize(1450,900)
        self.db=DB(DB_PATH)
        self.searcher=SearchEngine(self.db)
        self.jina=JinaService()
        self.face=InsightFaceService()
        self.current_rows=[]
        self.ref_face_path=None
        self.threads=[]
        self.analytics_started=None; self.analytics_total=0; self.analytics_done=0
        self._build_ui()
        self.refresh_library()

    def _build_ui(self):
        root=QWidget(); self.setCentralWidget(root)
        outer=QVBoxLayout(root)

        top=QHBoxLayout()
        self.btn_folder=QPushButton('Add Folder')
        self.btn_folder.clicked.connect(self.add_folder)
        self.btn_refresh=QPushButton('All Photos'); self.btn_refresh.clicked.connect(self.refresh_library)
        self.btn_sem_index=QPushButton('Index Semantic (Jina)'); self.btn_sem_index.clicked.connect(lambda:self.index_selected('semantic'))
        self.btn_face_index=QPushButton('Index Faces (InsightFace)'); self.btn_face_index.clicked.connect(lambda:self.index_selected('face'))
        self.btn_both=QPushButton('Index Both'); self.btn_both.clicked.connect(lambda:self.index_selected('both'))
        self.cpu_only=QCheckBox('Force CPU')
        self.btn_diagnostics=QPushButton('Diagnostics'); self.btn_diagnostics.clicked.connect(self.show_diagnostics)
        for w in [self.btn_folder,self.btn_refresh,self.btn_sem_index,self.btn_face_index,self.btn_both,self.cpu_only,self.btn_diagnostics]: top.addWidget(w)
        top.addStretch(1)
        self.stats=QLabel(); top.addWidget(self.stats)
        outer.addLayout(top)

        searchbar=QHBoxLayout()
        self.mode=QComboBox(); self.mode.addItems(['Text/Tag','Semantic','Face','Hybrid'])
        self.query=QLineEdit(); self.query.setPlaceholderText('e.g. Shivanagowda giving a presentation / birthday / stage / Hindi query')
        self.ref_btn=QPushButton('Choose Reference Face…'); self.ref_btn.clicked.connect(self.choose_ref_face)
        self.beta=QDoubleSpinBox(); self.beta.setRange(0,50); self.beta.setValue(10); self.beta.setSingleStep(1); self.beta.setPrefix('β=')
        self.face_k=QSpinBox(); self.face_k.setRange(5,500); self.face_k.setValue(50); self.face_k.setPrefix('Face-K=')
        go=QPushButton('Search'); go.clicked.connect(self.do_search)
        searchbar.addWidget(self.mode); searchbar.addWidget(self.query,1); searchbar.addWidget(self.ref_btn); searchbar.addWidget(self.beta); searchbar.addWidget(self.face_k); searchbar.addWidget(go)
        outer.addLayout(searchbar)

        split=QSplitter(Qt.Orientation.Horizontal)
        self.grid=QListWidget(); self.grid.setViewMode(QListWidget.ViewMode.IconMode); self.grid.setIconSize(QSize(180,135)); self.grid.setResizeMode(QListWidget.ResizeMode.Adjust); self.grid.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection); self.grid.itemSelectionChanged.connect(self.selection_changed)
        split.addWidget(self.grid)

        side=QWidget(); sv=QVBoxLayout(side)
        info=QGroupBox('Selected photo'); form=QFormLayout(info)
        self.path_label=QLabel(''); self.path_label.setWordWrap(True)
        self.tags_line=QLineEdit(); self.tags_line.setPlaceholderText('comma-separated tags')
        self.notes=QTextEdit(); self.notes.setPlaceholderText('Personal / episodic notes')
        save=QPushButton('Save Tags + Notes'); save.clicked.connect(self.save_current_metadata)
        form.addRow('Path',self.path_label); form.addRow('Tags',self.tags_line); form.addRow('Notes',self.notes); form.addRow(save)
        sv.addWidget(info)

        bulk=QGroupBox('Mass / Bulk tagging'); b=QFormLayout(bulk)
        self.bulk_tags=QLineEdit(); self.bulk_tags.setPlaceholderText('conference, ICMLDE 2026, Falcon Bakes')
        add=QPushButton('Add Tags to Selected'); add.clicked.connect(self.bulk_add_tags)
        remove=QPushButton('Remove One Tag from Selected'); remove.clicked.connect(self.bulk_remove_tag)
        b.addRow('Tags',self.bulk_tags); b.addRow(add); b.addRow(remove)
        sv.addWidget(bulk)

        modelbox=QGroupBox('Model policy'); mf=QFormLayout(modelbox)
        mf.addRow(QLabel('Jina: jinaai/jina-clip-v2, 1024-D by default'))
        mf.addRow(QLabel('InsightFace: buffalo_l, 512-D face embeddings'))
        mf.addRow(QLabel('Jina uses CPU automatically below 6-GB VRAM; InsightFace may still use CUDA.'))
        sv.addWidget(modelbox)

        analytics=QGroupBox('Live indexing analytics'); af=QFormLayout(analytics)
        self.index_map=IndexMap(); self.analytics_stage=QLabel('Idle')
        self.analytics_counts=QLabel('0 processed • 0 pending')
        self.analytics_rate=QLabel('— images/min • — sec/image')
        self.analytics_eta=QLabel('ETA —')
        af.addRow(self.index_map); af.addRow('Stage',self.analytics_stage)
        af.addRow('Queue',self.analytics_counts); af.addRow('Speed',self.analytics_rate); af.addRow('Remaining',self.analytics_eta)
        sv.addWidget(analytics)
        sv.addStretch(1)
        split.addWidget(side); split.setSizes([1080,360])
        outer.addWidget(split,1)

        progress_row=QHBoxLayout()
        self.progress=QProgressBar(); self.progress.setVisible(False)
        self.cancel_btn=QPushButton('Cancel'); self.cancel_btn.setVisible(False)
        self.cancel_btn.clicked.connect(self.cancel_operation)
        progress_row.addWidget(self.progress,1); progress_row.addWidget(self.cancel_btn)
        outer.addLayout(progress_row)
        self.status=QLabel('Ready'); outer.addWidget(self.status)

    def selected_ids(self):
        return [int(i.data(Qt.ItemDataRole.UserRole)) for i in self.grid.selectedItems()]

    def make_thumb(self,path,pid):
        out=THUMB_DIR/f'{pid}.jpg'
        try:
            if not out.exists() or out.stat().st_mtime < Path(path).stat().st_mtime:
                with Image.open(path) as im:
                    im=im.convert('RGB'); im.thumbnail((360,270)); im.save(out,'JPEG',quality=82)
            return str(out)
        except Exception: return None

    def show_rows(self,rows,scores=None):
        self.grid.clear(); self.current_rows=rows
        scoremap=scores or {}
        for r in rows:
            pid=int(r['id']); thumb=self.make_thumb(r['path'],pid)
            text=r['filename']
            if pid in scoremap: text += f"\n{scoremap[pid]}"
            item=QListWidgetItem(QIcon(thumb) if thumb else QIcon(),text)
            item.setData(Qt.ItemDataRole.UserRole,pid); item.setToolTip(r['path'])
            self.grid.addItem(item)
        self.update_stats()

    def refresh_library(self):
        rows=self.db.list_photos(); self.show_rows(rows[:1000])
        if len(rows)>1000: self.status.setText(f'Showing newest 1,000 of {len(rows):,} photos')

    def add_folder(self):
        folder=QFileDialog.getExistingDirectory(self,'Select photo folder')
        if not folder: return
        self._start_analytics('Scanning folder',0)
        self._run(self._scan_job,folder)

    def _scan_job(self,progress,cancel,folder):
        paths=[p for p in Path(folder).rglob('*') if p.is_file() and p.suffix.lower() in IMG_EXTS]
        count=0
        for i,p in enumerate(paths,1):
            if cancel.is_set(): self.db.commit(); return f'Scan cancelled: {count:,} photos added'
            try:
                with Image.open(p) as im: width,height=im.size
                stat=p.stat(); self.db.add_photo(str(p),width,height,stat.st_mtime,stat.st_mtime_ns,stat.st_size,commit=False)
                count+=1
                if i%100==0: self.db.commit()
            except Exception: LOGGER.warning("Could not scan image %s",p,exc_info=True)
            progress(i,len(paths),f'Scanning: {p.name} ({i:,}/{len(paths):,})')
        self.db.commit(); return f'Folder scan complete: {count:,} photos added/scanned'

    def selection_changed(self):
        ids=self.selected_ids()
        if len(ids)==1:
            r=self.db.photo(ids[0]); self.path_label.setText(r['path']); self.tags_line.setText(', '.join(self.db.tags_for(ids[0]))); self.notes.setPlainText(r['notes'] or '')
        elif len(ids)>1:
            self.path_label.setText(f'{len(ids)} photos selected'); self.tags_line.clear(); self.notes.clear()
        else:
            self.path_label.clear(); self.tags_line.clear(); self.notes.clear()

    def save_current_metadata(self):
        ids=self.selected_ids()
        if len(ids)!=1:
            QMessageBox.information(self,'Select one photo','Individual metadata editing requires exactly one selected photo.'); return
        pid=ids[0]
        self.db.set_notes(pid,self.notes.toPlainText())
        tags=[x.strip() for x in self.tags_line.text().split(',') if x.strip()]
        # Additive model preserves existing tags; removal is explicit through bulk remove.
        self.db.replace_tags(pid,tags)
        self.status.setText('Saved notes and tags.'); self.selection_changed(); self.update_stats()

    def bulk_add_tags(self):
        ids=self.selected_ids(); tags=[x.strip() for x in self.bulk_tags.text().split(',') if x.strip()]
        if not ids or not tags: return
        self.db.add_tags(ids,tags); self.status.setText(f'Added {len(tags)} tag(s) to {len(ids)} photo(s).'); self.update_stats()

    def bulk_remove_tag(self):
        ids=self.selected_ids(); tag=self.bulk_tags.text().strip()
        if not ids or not tag: return
        if ',' in tag:
            QMessageBox.information(self,'One tag at a time','For removal, enter one exact tag.'); return
        self.db.remove_tag(ids,tag); self.status.setText(f'Removed tag “{tag}” from selected photos.'); self.update_stats()

    def choose_ref_face(self):
        p,_=QFileDialog.getOpenFileName(self,'Choose a clear reference face image','','Images (*.jpg *.jpeg *.png *.webp *.bmp)')
        if p: self.ref_face_path=p; self.ref_btn.setText('Reference: '+Path(p).name)

    def _run(self, fn, *args):
        if self.threads:
            QMessageBox.information(
                self,'Operation already running',
                'Wait for the current operation to finish, or cancel it first.'
            )
            return
        t=QThread(); w=Worker(fn,*args); w.moveToThread(t); t.started.connect(w.run)
        w.progress.connect(self.on_progress); w.done.connect(self.on_done); w.error.connect(self.on_error)
        w.done.connect(t.quit); w.error.connect(t.quit); t.finished.connect(lambda:self._cleanup_thread(t,w))
        self.threads.append((t,w)); self.progress.setVisible(True)
        self.cancel_btn.setVisible(True); t.start()

    def cancel_operation(self):
        for _,worker in self.threads:
            worker.cancel()
        self.cancel_btn.setEnabled(False)
        self.status.setText('Cancellation requested; finishing the current image…')

    def _cleanup_thread(self,t,w):
        self.threads=[x for x in self.threads if x[0] is not t]
        self.cancel_btn.setEnabled(True)
        w.deleteLater(); t.deleteLater()

    def on_progress(self,i,n,msg):
        self.progress.setMaximum(max(1,n)); self.progress.setValue(i); self.status.setText(msg)
        self._update_analytics(i,n,msg)
    def on_error(self,title,message):
        self.progress.setVisible(False); self.cancel_btn.setVisible(False)
        self.status.setText(title)
        QMessageBox.critical(self,title,message)

    def index_selected(self,kind):
        ids=self.selected_ids() or [int(r['id']) for r in self.db.list_photos()]
        if not ids: return
        self.jina.force_cpu=self.cpu_only.isChecked(); self.face.force_cpu=self.cpu_only.isChecked()
        rows=self.db.list_photos(ids)
        pending=0
        if kind in ('semantic','both'):
            pending+=sum(1 for r in rows if not r['indexed_semantic'] or r['semantic'] is None)
        if kind in ('face','both'):
            pending+=sum(1 for r in rows if not r['indexed_face'])
        self._start_analytics({'semantic':'Semantic indexing','face':'Face indexing','both':'Semantic + face indexing'}[kind],pending)
        self.progress.setMaximum(max(1,pending)); self.progress.setValue(0)
        self.progress.setVisible(True); self.status.setText('Downloading/loading the first model…')
        self._run(self._index_job,ids,kind)

    def _start_analytics(self,stage,total):
        self.analytics_started=time.monotonic(); self.analytics_total=total; self.analytics_done=0
        self.analytics_stage.setText(stage); self.analytics_counts.setText('Model loading • 0 completed')
        self.analytics_rate.setText('Measuring…'); self.analytics_eta.setText('ETA calculating…')
        self.index_map.set_progress(0,total)

    def _update_analytics(self,done,total,msg):
        if self.analytics_started is None: self.analytics_started=time.monotonic()
        self.analytics_done=done; self.analytics_total=total
        elapsed=max(.001,time.monotonic()-self.analytics_started); rate=done/elapsed
        pending=max(0,total-done); eta=pending/rate if rate else 0
        stage=msg.split(':',1)[0].strip().title()
        self.analytics_stage.setText(stage); self.analytics_counts.setText(f'{done:,} processed • {pending:,} pending')
        self.analytics_rate.setText(f'{rate*60:.1f} images/min • {1/rate:.2f} sec/image' if rate else 'Measuring…')
        if eta>=3600: eta_text=f'{eta/3600:.1f} hours'
        elif eta>=60: eta_text=f'{eta/60:.1f} minutes'
        else: eta_text=f'{eta:.0f} seconds'
        self.analytics_eta.setText(f'ETA {eta_text} • elapsed {elapsed/60:.1f} min')
        self.index_map.set_progress(done,total)

    def _index_job(self,progress,cancel,ids,kind):
        rows=self.db.list_photos(ids)
        stages=[]
        if kind in ('semantic','both'): stages.append('semantic')
        if kind in ('face','both'): stages.append('face')
        candidates={
            'semantic':[r for r in rows if not r['indexed_semantic'] or r['semantic'] is None],
            'face':[r for r in rows if not r['indexed_face']],
        }
        pending_total=sum(len(candidates[s]) for s in stages)
        total=max(1,pending_total); completed=0; indexed=0
        skipped=len(rows)*len(stages)-pending_total
        if cancel.is_set():
            self.jina.unload(); self.face.unload()
            return f'Indexing cancelled: {indexed} indexed, {skipped} unchanged'
        for stage in stages:
            # The two large models are never intentionally GPU-resident together.
            if stage=='semantic':
                self.face.unload()
            else:
                self.jina.unload()
            for row in candidates[stage]:
                if cancel.is_set():
                    self.jina.unload(); self.face.unload()
                    return f'Indexing cancelled: {indexed} indexed, {skipped} unchanged'
                completed+=1
                if not self.db.needs_index(row['id'],stage):
                    skipped+=1
                    progress(completed,total,f'{stage}: {row["filename"]} ({completed}/{total})')
                    continue
                if stage=='semantic':
                    vector=self.jina.encode_image(row['path'])
                    self.db.save_semantic(row['id'],vector)
                else:
                    faces=self.face.detect(row['path'])
                    self.db.replace_faces(row['id'],faces)
                indexed+=1
                progress(completed,total,f'{stage}: {row["filename"]} ({completed}/{total})')
            if stage=='semantic':
                self.jina.unload()
            else:
                self.face.unload()
        return f'Indexing complete: {indexed} indexed, {skipped} unchanged'

    def do_search(self):
        mode=self.mode.currentText(); q=self.query.text().strip(); self.jina.force_cpu=self.cpu_only.isChecked(); self.face.force_cpu=self.cpu_only.isChecked()
        if mode=='Text/Tag':
            self.show_rows(self.db.tag_search(q)); return
        if mode in ('Face','Hybrid') and not self.ref_face_path:
            QMessageBox.information(self,'Reference face required','Choose a reference face image first.'); return
        if mode in ('Semantic','Hybrid') and not q:
            QMessageBox.information(self,'Query required','Enter a semantic text query.'); return
        self._run(self._search_job,mode,q,self.ref_face_path,self.beta.value(),self.face_k.value())

    def _search_job(self,progress,cancel,mode,q,ref,beta,face_k):
        progress(1,3,'Loading Jina and preparing the query embedding…')
        if cancel.is_set(): return 'Search cancelled'
        if mode=='Semantic':
            self.face.unload()
            qv=self.jina.encode_text(q); self.jina.unload()
            hits=self.searcher.semantic_search(qv,100)
            rows=self.db.list_photos([x[0] for x in hits]); scores={pid:f'Sem {s:.3f}' for pid,s in hits}; self._pending=(rows,scores)
        elif mode=='Face':
            self.jina.unload()
            fv=self.face.best_face_embedding(ref); self.face.unload()
            hits=self.searcher.face_search(fv,100)
            rows=self.db.list_photos([x[0] for x in hits]); scores={pid:f'Face {s:.3f}' for pid,s in hits}; self._pending=(rows,scores)
        else:
            self.face.unload()
            qv=self.jina.encode_text(q); self.jina.unload()
            if cancel.is_set(): return 'Search cancelled'
            progress(2,3,'Encoding reference face…')
            fv=self.face.best_face_embedding(ref); self.face.unload()
            hits=self.searcher.hybrid(qv,fv,100,beta=beta,face_candidates=face_k)
            rows=self.db.list_photos([x[0] for x in hits]); scores={pid:f'H {tot:.3f} | S {ss:.3f} | F {fs:.3f}' for pid,tot,ss,fs in hits}; self._pending=(rows,scores)
        progress(3,3,'Rendering results…')
        # UI rendering must happen on main thread; queue payload via return marker.
        return ('SEARCH_RESULTS', self._pending)

    def on_done(self,result):
        self.progress.setVisible(False); self.cancel_btn.setVisible(False)
        if isinstance(result,tuple) and result and result[0]=='SEARCH_RESULTS':
            rows,scores=result[1]; self.show_rows(rows,scores); self.status.setText(f'{len(rows)} result(s)')
        else:
            self.status.setText(str(result) if result else 'Done'); self.refresh_library()

    def update_stats(self):
        s=self.db.stats(); self.stats.setText(f"Photos {s['photos'] or 0} | Jina {s['semantic_indexed'] or 0} | Face-indexed {s['face_indexed'] or 0} | Faces {s['faces'] or 0} | Tags {s['tags'] or 0}")

    def show_diagnostics(self):
        values=collect_diagnostics(self.db,self.jina,self.face)
        dialog=QDialog(self); dialog.setWindowTitle('MyMulMe Diagnostics')
        dialog.resize(820,560)
        layout=QVBoxLayout(dialog)
        table=QTableWidget(len(values),2)
        table.setHorizontalHeaderLabels(['Item','Detected value'])
        for row,(name,value) in enumerate(values.items()):
            table.setItem(row,0,QTableWidgetItem(name))
            table.setItem(row,1,QTableWidgetItem(str(value)))
        table.horizontalHeader().setSectionResizeMode(0,QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(1,QHeaderView.ResizeMode.Stretch)
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(table); layout.addWidget(buttons)
        dialog.exec()

    def closeEvent(self,event):
        if self.threads:
            self.cancel_operation()
            QMessageBox.information(
                self,'Stopping current operation',
                'MyMulMe is cancelling the current operation. Close the window again after it stops.'
            )
            event.ignore()
            return
        try: self.jina.unload(); self.face.unload()
        except Exception: pass
        try: self.db.close()
        except Exception: LOGGER.warning('Could not close database cleanly',exc_info=True)
        event.accept()

def run_app():
    app=QApplication(sys.argv)
    win=MainWindow(); win.show()
    sys.exit(app.exec())
