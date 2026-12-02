"""Native Qt explorer. Run: python3 app.py. No browser or server required."""
import sys, json, base64, subprocess, shutil, math, time
from pathlib import Path
import numpy as np
from PyQt5.QtCore import Qt, QTimer, QThread, pyqtSignal, QPointF, QRectF
from PyQt5.QtGui import QColor, QPainter, QPen, QImage, QPixmap, QPolygonF
from PyQt5.QtWidgets import (QApplication,QMainWindow,QWidget,QVBoxLayout,QHBoxLayout,QLabel,QPushButton,QComboBox,QSlider,QCheckBox,QFileDialog,QMessageBox,QSplitter,QTableWidget,QTableWidgetItem,QHeaderView,QFrame,QDoubleSpinBox)
ROOT=Path(__file__).resolve().parent

class Dataset:
    def __init__(self,path):
        self.path=Path(path); d=json.loads(self.path.read_text())
        if d.get('schema')!='miniscope-explorer-v1': raise ValueError('Unsupported format. Use dataset.json from the MiniAn converter.')
        self.cells=d['cells']; self.n=len(self.cells); self.frames=int(d['nFrames'])
        if self.n<1 or self.frames<2: raise ValueError('Dataset is empty or too short.')
        self.width=int(d['width']); self.height=int(d['height']); self.fps=d.get('fps')
        if self.width<=0 or self.height<=0 or (self.fps is not None and (not math.isfinite(self.fps) or self.fps<=0)): raise ValueError('Invalid dimensions or frame rate.')
        self.C=np.frombuffer(base64.b64decode(d['C']),dtype='<f4').reshape(self.n,self.frames)
        self.S=np.frombuffer(base64.b64decode(d['S']),dtype='<f4').reshape(self.n,self.frames)
        self.R=np.frombuffer(base64.b64decode(d['correlation']),dtype='<f4').reshape(self.n,self.n)
        if not all(np.isfinite(a).all() for a in [self.C,self.S,self.R]): raise ValueError('Data contains invalid values.')
        self.maxima=[np.maximum(self.C.max(axis=1),1e-12),np.maximum(self.S.max(axis=1),1e-12)]
        self.xy=np.array([[c['x'],c['y']] for c in self.cells])
        if len({c['id'] for c in self.cells})!=self.n or not np.isfinite(self.xy).all(): raise ValueError('Invalid identifiers or positions.')
        self.projection=QImage.fromData(base64.b64decode(d['projection'].split(',',1)[1]))
        self.source=d.get('source','Not provided');self.video_file=d.get('video')

class VideoLoader(QThread):
    loaded=pyqtSignal(object); failed=pyqtSignal(str)
    def __init__(self,path,expected,width=752,height=480): super().__init__(); self.path=path; self.expected=expected;self.ratio=width/height
    def run(self):
        try:
            if not shutil.which('ffmpeg'): raise RuntimeError('FFmpeg was not found. Traces remain available.')
            # Bound decoded video memory to ~180 MB, including longer recordings.
            w=min(376,max(64,int(math.sqrt(180_000_000/max(self.expected,1)*self.ratio)))); w-=w%2; h=round(w/self.ratio)
            proc=subprocess.Popen(['ffmpeg','-v','error','-i',str(self.path),'-vf',f'scale={w}:{h}','-f','rawvideo','-pix_fmt','gray','-'],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
            images=[]; size=w*h
            try:
                while not self.isInterruptionRequested():
                    chunk=proc.stdout.read(size)
                    if len(chunk)!=size: break
                    images.append(QImage(chunk,w,h,w,QImage.Format_Grayscale8).copy())
                    if len(images)>self.expected: raise ValueError('Video has more frames than the dataset.')
            finally:
                proc.stdout.close()
                if proc.poll() is None: proc.terminate()
                proc.wait()
            if self.isInterruptionRequested(): return
            if len(images)!=self.expected: raise ValueError('Video frame count does not match the traces.')
            self.loaded.emit(images)
        except Exception as e: self.failed.emit(str(e))

class MapView(QWidget):
    def __init__(self,app):
        super().__init__(); self.app=app; self.setMinimumSize(350,280); self.drag_origin=None; self.dragged=False; self.setCursor(Qt.OpenHandCursor)
        self.reset_button=QPushButton('Reset camera',self);self.reset_button.clicked.connect(self.reset_camera);self.reset_button.adjustSize()
    def resizeEvent(self,event):
        self.reset_button.move(self.width()-self.reset_button.width()-12,self.height()-self.reset_button.height()-12)
    def project(self,xy):
        d=self.app.data; angle=math.radians(self.app.rotation); tilt=math.radians(self.app.tilt); c,s=math.cos(angle),math.sin(angle)
        scale=min((self.width()-70)/(abs(c)*d.width+abs(s)*d.height),(self.height()-65)/((abs(s)*d.width+abs(c)*d.height)*math.cos(tilt)))
        rot=np.array([[c,s],[-s,c]])
        pts=(np.asarray(xy)-[d.width/2,d.height/2])@rot
        pts[:,1]*=math.cos(tilt)
        return pts*scale+[self.width()/2,self.height()/2]
    def paintEvent(self,event):
        a=self.app; d=a.data; p=QPainter(self); p.setRenderHint(QPainter.Antialiasing); p.fillRect(self.rect(),QColor('#14171b'))
        corners=self.project([[0,0],[d.width,0],[0,d.height],[d.width,d.height]])
        if a.background.isChecked():
            from PyQt5.QtGui import QTransform
            p.save(); p.setOpacity(.6); p.setTransform(QTransform((corners[1,0]-corners[0,0])/d.width,(corners[1,1]-corners[0,1])/d.width,(corners[2,0]-corners[0,0])/d.height,(corners[2,1]-corners[0,1])/d.height,*corners[0])); p.drawImage(QRectF(0,0,d.width,d.height),d.projection); p.restore()
        p.setPen(QPen(QColor('#49647b'),1));p.drawPolygon(QPolygonF([QPointF(*corners[i]) for i in [0,1,3,2]]))
        points=self.project(d.xy)
        if a.network.isChecked():
            for j,r in a.neighbors(): p.setPen(QPen(QColor(141,181,211,160),1+r));p.drawLine(QPointF(*points[a.selected]),QPointF(*points[j]))
        sig=[d.C,d.S][a.signal.currentIndex()]; vals=np.maximum(0,sig[:,a.frame]/d.maxima[a.signal.currentIndex()])
        for i,cell in enumerate(d.cells):
            color=a.cell_color(i) if i in a.comparisons else QColor('#69e6cd'); color.setAlphaF(float(.14+.86*min(1,vals[i])));p.setPen(QPen(color,1.5))
            footprint=np.array(cell['footprint'][::2])
            if len(footprint): p.drawPoints(QPolygonF([QPointF(*pt) for pt in self.project(footprint)]))
            if i==a.selected or i in a.comparisons:
                p.setPen(QPen(a.cell_color(i),2));p.drawEllipse(QPointF(*points[i]),7,7);p.drawText(QPointF(points[i,0]+10,points[i,1]-7),str(cell['id']))
        p.setPen(QColor('#a8bfd2'));p.drawText(14,22,'Observed plane · pixels');p.end()
    def mousePressEvent(self,e):
        if e.button()!=Qt.LeftButton:return
        self.drag_origin=e.pos();self.dragged=False;self.start_angles=(self.app.rotation,self.app.tilt);self.setCursor(Qt.ClosedHandCursor)
    def mouseMoveEvent(self,e):
        if self.drag_origin is None:return
        delta=e.pos()-self.drag_origin
        if delta.manhattanLength()>=5:self.dragged=True
        if self.dragged:
            self.app.rotation=(self.start_angles[0]+delta.x()*.45+180)%360-180
            self.app.tilt=max(-70,min(70,self.start_angles[1]+delta.y()*.35));self.update()
    def mouseReleaseEvent(self,e):
        if e.button()!=Qt.LeftButton or self.drag_origin is None:return
        self.drag_origin=None;self.setCursor(Qt.OpenHandCursor)
        if self.dragged:return
        pts=self.project(self.app.data.xy);dist=np.linalg.norm(pts-[e.x(),e.y()],axis=1);i=int(dist.argmin())
        if dist[i]<18:
            if e.modifiers()&Qt.ShiftModifier:self.app.toggle_comparison(i)
            else:self.app.cell.setCurrentIndex(i)
    def reset_camera(self):
        self.app.rotation=0.;self.app.tilt=0.;self.drag_origin=None;self.dragged=False;self.setCursor(Qt.OpenHandCursor);self.update()

class TraceView(QWidget):
    def __init__(self,app):super().__init__();self.app=app;self.setMinimumHeight(170)
    def paintEvent(self,event):
        a=self.app;d=a.data;p=QPainter(self);p.setRenderHint(QPainter.Antialiasing);left,right,top,bottom=45,self.width()-18,25,self.height()-40
        p.setPen(QPen(QColor('#33495e'),1));p.drawRect(QRectF(left,top,right-left,bottom-top));p.setPen(QColor('#acbfd0'));p.drawText(5,16,'Relative amplitude')
        for v in [0,.5,1]:p.drawText(5,int(bottom-v*(bottom-top)+4),str(v))
        for k in range(5):
            t=k*(d.frames-1)/4; label=f'{t/d.fps:.1f}' if d.fps else str(round(t));x=left+k*(right-left)/4
            p.drawText(QRectF(x-28,bottom+6,56,18),Qt.AlignCenter,label)
        p.drawText(QRectF(left,bottom+23,right-left,16),Qt.AlignRight,'Nominal time (s)' if d.fps else 'Frame')
        values=[d.C,d.S][a.signal.currentIndex()];maxima=d.maxima[a.signal.currentIndex()]
        for i in [a.selected,*sorted(a.comparisons)]:
            if i<0:continue
            p.setPen(QPen(a.cell_color(i) if i in a.comparisons else QColor('#69e6cd'),1.3));points=[QPointF(left+t/(d.frames-1)*(right-left),bottom-float(max(0,v))/maxima[i]*(bottom-top)) for t,v in enumerate(values[i])];p.drawPolyline(QPolygonF(points))
        x=left+a.frame/(d.frames-1)*(right-left);p.setPen(QColor('#e9f5ff'));p.drawLine(QPointF(x,top),QPointF(x,bottom));p.end()
    def mousePressEvent(self,e):self.app.pause();self.app.seek.setValue(round(np.clip((e.x()-45)/(self.width()-63),0,1)*(self.app.data.frames-1)))

class Explorer(QMainWindow):
    def __init__(self,path):
        super().__init__();self.data=Dataset(path);self.frame=0;self.selected=0;self.comparisons=set();self.images=[];self.loader=None;self.playing=False
        self.setWindowTitle('MiniCalcium Trace — neuronal activity');self.resize(1380,960)
        root=QWidget();self.setCentralWidget(root);layout=QVBoxLayout(root);layout.setContentsMargins(32,24,32,20);layout.setSpacing(18)
        header=QHBoxLayout();title=QLabel('MiniCalcium Trace');title.setObjectName('title');header.addWidget(title);header.addStretch();rawbtn=QPushButton('Import videos');rawbtn.clicked.connect(self.import_raw);header.addWidget(rawbtn);openbtn=QPushButton('Open data…');openbtn.clicked.connect(self.open_data);header.addWidget(openbtn);layout.addLayout(header)
        self.subtitle=QLabel();self.subtitle.hide()
        controls=QHBoxLayout();self.play=QPushButton('▶');self.play.setAccessibleName('Play');self.play.setToolTip('Play');self.play.setFixedWidth(48);self.play.setObjectName('primary');self.play.clicked.connect(self.toggle);controls.addWidget(self.play);self.seek=QSlider(Qt.Horizontal);self.seek.valueChanged.connect(self.set_frame);controls.addWidget(self.seek,1);self.clock=QLabel();self.clock.setMinimumWidth(215);controls.addWidget(self.clock);self.speed=QComboBox();self.speed.addItems(['0.5×','1×','2×']);self.speed.setCurrentIndex(1);self.speed.currentIndexChanged.connect(self.restart_clock);controls.addWidget(self.speed);layout.addLayout(controls)
        splitter=QSplitter(Qt.Horizontal);layout.addWidget(splitter,1)
        left=QFrame();left.setObjectName('panel');ll=QVBoxLayout(left);ll.setContentsMargins(0,12,24,0);ll.setSpacing(14)
        ll.addWidget(self.heading('Field of view'))
        tools=QHBoxLayout();self.signal=QComboBox();self.signal.addItems(['Calcium activity','Estimated events']);self.signal.currentIndexChanged.connect(self.redraw);tools.addWidget(self.signal);self.background=QCheckBox('Background image');self.background.setChecked(True);self.background.toggled.connect(self.redraw);tools.addWidget(self.background);self.network=QCheckBox('Associations');self.network.toggled.connect(self.redraw);tools.addWidget(self.network);tools.addStretch();ll.addLayout(tools)
        self.tilt=0.;self.rotation=0.
        self.map=MapView(self);ll.addWidget(self.map,3)
        selectors=QHBoxLayout();self.cell=QComboBox();self.compare=QComboBox()
        for label,box in [('Target cell',self.cell),('Comparisons',self.compare)]:selectors.addWidget(QLabel(label));selectors.addWidget(box)
        selectors.addStretch();ll.addLayout(selectors);self.cell.currentIndexChanged.connect(self.selection);add=QPushButton('Add / remove');add.clicked.connect(lambda:self.toggle_comparison(self.compare.currentIndex()-1));selectors.addWidget(add);clear=QPushButton('Clear');clear.clicked.connect(self.clear_comparisons);selectors.addWidget(clear)
        self.details=QLabel();self.details.setObjectName('accent');ll.addWidget(self.details);ll.addWidget(self.heading('Activity'));self.trace=TraceView(self);ll.addWidget(self.trace,1)
        self.legend=QLabel();self.legend.setWordWrap(True);ll.addWidget(self.legend);splitter.addWidget(left)
        right=QFrame();right.setObjectName('aside');rl=QVBoxLayout(right);rl.setContentsMargins(24,12,0,0);rl.setSpacing(16);rl.addWidget(self.heading('Original video'))
        self.video=QLabel('Preparing video…');self.video.setAlignment(Qt.AlignCenter);self.video.setMinimumSize(260,170);self.video.setObjectName('video');rl.addWidget(self.video,2);self.video_note=QLabel();self.video_note.setWordWrap(True);self.video_note.setObjectName('muted');self.video_note.hide()
        rl.addWidget(self.heading('Associations'));threshold=QHBoxLayout();threshold.addWidget(QLabel('Minimum correlation'));self.threshold=QDoubleSpinBox();self.threshold.setRange(0,1);self.threshold.setSingleStep(.05);self.threshold.setValue(.7);self.threshold.valueChanged.connect(self.update_neighbors);threshold.addWidget(self.threshold);threshold.addStretch();rl.addLayout(threshold)
        self.table=QTableWidget(0,2);self.table.setHorizontalHeaderLabels(['Cell','Correlation']);self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch);self.table.verticalHeader().hide();self.table.setShowGrid(False);self.table.setAlternatingRowColors(False);self.table.verticalHeader().setDefaultSectionSize(36);self.table.setEditTriggers(QTableWidget.NoEditTriggers);self.table.setSelectionBehavior(QTableWidget.SelectRows);self.table.cellClicked.connect(self.pick_neighbor);rl.addWidget(self.table,2)
        note=QLabel('Exploratory associations · click to compare');note.setToolTip('Up to 10 positive Pearson correlations of C over the entire recording. No significance test or causal direction.');note.setWordWrap(True);note.setObjectName('muted');rl.addWidget(note);splitter.addWidget(right);splitter.setSizes([850,430])
        footer=QLabel('Single plane · depth not measured     |     Associations do not demonstrate synapses');footer.setObjectName('muted');footer.setWordWrap(True);layout.addWidget(footer)
        self.timer=QTimer();self.timer.setInterval(40);self.timer.timeout.connect(self.tick);self.populate();self.load_demo_video()
    def heading(self,text):w=QLabel(text);w.setObjectName('heading');return w
    def populate(self):
        d=self.data;self.subtitle.setToolTip(f'{d.width} × {d.height} pixels · {d.frames} frames · nominal rate: {d.fps}');self.subtitle.setText(f'{d.n} cellular components  ·  '+(f'{d.frames/d.fps:.0f} s of recording' if d.fps else f'{d.frames} frames'))
        self.cell.blockSignals(True);self.compare.blockSignals(True);self.cell.clear();self.compare.clear();self.compare.addItem('Choose a cell')
        for c in d.cells:self.cell.addItem(str(c['id']));self.compare.addItem(str(c['id']))
        self.selected=int(np.linalg.norm(d.xy-[d.width/2,d.height/2],axis=1).argmin());self.cell.setCurrentIndex(self.selected);self.comparisons=set();self.cell.blockSignals(False);self.compare.blockSignals(False);self.seek.setRange(0,d.frames-1);self.seek.setValue(0);self.selection();self.set_frame(0)
    def selection(self,*args):
        self.selected=max(0,self.cell.currentIndex());self.comparisons.discard(self.selected);c=self.data.cells[self.selected];self.details.setText(f"Target cell {c['id']}     ·     Position {c['x']:.0f}, {c['y']:.0f} px");self.update_neighbors()
    def cell_color(self,i):
        return QColor("#69e6cd") if i==self.selected else QColor.fromHsv(int(i*137.508+25)%360,130,255)
    def toggle_comparison(self,i):
        if i<0 or i==self.selected:return
        if i in self.comparisons:self.comparisons.remove(i)
        else:self.comparisons.add(i)
        self.update_neighbors()
    def clear_comparisons(self):
        self.comparisons.clear();self.update_neighbors()
    def neighbors(self):
        row=self.data.R[self.selected];idx=np.argsort(-row);return [(int(i),float(row[i])) for i in idx if i!=self.selected and row[i]>=self.threshold.value()][:10]
    def update_neighbors(self,*args):
        self.neighbor_rows=self.neighbors();self.table.setRowCount(len(self.neighbor_rows))
        for k,(j,r) in enumerate(self.neighbor_rows):self.table.setItem(k,0,QTableWidgetItem(str(self.data.cells[j]['id'])));self.table.setItem(k,1,QTableWidgetItem(f'{r:.3f}'))
        self.legend.setText(' · '.join(f'<span style="color:{self.cell_color(i).name()}">{"Target" if i==self.selected else "Comparison"} {self.data.cells[i]["id"]}</span>' for i in [self.selected,*sorted(self.comparisons)]))
        self.redraw()
    def pick_neighbor(self,row,col):self.toggle_comparison(self.neighbor_rows[row][0])
    def redraw(self,*args):
        if hasattr(self,'trace'):self.map.update();self.trace.update()
    def set_frame(self,value):
        self.frame=value;d=self.data;self.clock.setText(f'Frame {value} / {d.frames-1}'+(f'  ·  {value/d.fps:.2f} s' if d.fps else ''))
        if self.images:self.video.setPixmap(QPixmap.fromImage(self.images[value]).scaled(self.video.size(),Qt.KeepAspectRatio,Qt.SmoothTransformation))
        self.redraw()
        if self.playing and not getattr(self,'in_tick',False):self.restart_clock()
    def restart_clock(self,*args):self.started=time.monotonic();self.start_frame=self.frame
    def toggle(self):
        if self.playing:self.pause();return
        if self.frame>=self.data.frames-1:self.seek.setValue(0)
        self.playing=True;self.restart_clock();self.play.setText('Ⅱ');self.play.setAccessibleName('Pause');self.play.setToolTip('Pause');self.timer.start()
    def pause(self):self.playing=False;self.timer.stop();self.play.setText('▶');self.play.setAccessibleName('Play');self.play.setToolTip('Play')
    def tick(self):
        value=min(self.data.frames-1,self.start_frame+int((time.monotonic()-self.started)*(self.data.fps or 20)*[.5,1,2][self.speed.currentIndex()]));self.in_tick=True;self.seek.setValue(value);self.in_tick=False
        if value>=self.data.frames-1:self.pause()
    def stop_loader(self):
        if self.loader:self.loader.requestInterruption();self.loader.wait();self.loader=None
    def load_demo_video(self):
        self.images=[];self.video_note.hide()
        path=None
        if self.data.video_file:
            candidate=(self.data.path.parent/self.data.video_file).resolve()
            if candidate.parent==self.data.path.parent.resolve():path=candidate
        elif self.data.path.resolve()==(ROOT/'dataset.json').resolve():path=ROOT/'demo.mp4'
        if path is None:self.video.setText('No linked video');return
        self.video.setText('Preparing video…');self.loader=VideoLoader(path,self.data.frames,self.data.width,self.data.height);self.loader.loaded.connect(self.video_ready);self.loader.failed.connect(self.video_failed);self.loader.start()
    def import_raw(self):
        from raw_import_ui import RawImportDialog
        dialog=RawImportDialog(self)
        if dialog.exec_() and dialog.result_path:
            try:new=Dataset(dialog.result_path)
            except Exception as e:QMessageBox.warning(self,'Could not open result',str(e));return
            self.pause();self.stop_loader();self.data=new;self.images=[];self.populate();self.load_demo_video()
    def video_ready(self,images):self.images=images;self.video_note.setText('Synchronized by frame');self.video_note.setToolTip('Frame alignment; no independent timestamps to check for dropped frames.');self.set_frame(self.frame)
    def video_failed(self,message):self.video.setText('Video unavailable');self.video_note.setText(message);self.video_note.show()
    def open_data(self):
        path,_=QFileDialog.getOpenFileName(self,'Open dataset',str(ROOT),'JSON dataset (*.json)')
        if not path:return
        try:new=Dataset(path)
        except Exception as e:QMessageBox.warning(self,'Could not open',str(e));return
        self.pause();self.stop_loader();self.data=new;self.images=[];self.populate();self.load_demo_video()
    def closeEvent(self,event):self.pause();self.stop_loader();event.accept()

STYLE="""
QWidget{background:#18191c;color:#e4e5e8;font-family:"DejaVu Sans";font-size:13px}
QFrame#panel{background:transparent;border:0}
QFrame#aside{background:transparent;border:0;border-left:1px solid #323438}
QFrame#panel QLabel,QFrame#aside QLabel{background:transparent}
QLabel#title{font-size:28px;font-weight:600;letter-spacing:-1px}
QLabel#heading{font-size:15px;font-weight:500;padding:12px 0 4px}
QLabel#muted{color:#999da6;font-size:12px}
QLabel#accent{color:#a1a8b2;font-size:12px;padding:4px 0}
QLabel#video{background:#14171b;border-radius:3px}
QPushButton,QComboBox,QDoubleSpinBox,QLineEdit{background:#24262b;color:#d4d6dc;border:1px solid #3a3d45;border-radius:5px;padding:7px 10px;min-height:18px}
QPushButton:hover{background:#303339;border-color:#535760}QPushButton:pressed{background:#383c43}
QPushButton#primary{background:#9acdbb;color:#151c1a;border:0;padding:8px}
QPushButton#primary:hover{background:#b1ddcd}
QPushButton:focus,QComboBox:focus,QDoubleSpinBox:focus,QLineEdit:focus{border:1px solid #9acdbb}
QComboBox::drop-down{border:0;width:22px}QComboBox{padding-right:22px}
QCheckBox{spacing:7px;color:#b7bac2}QCheckBox::indicator{width:14px;height:14px;border:1px solid #60656e;border-radius:3px;background:#24262b}QCheckBox::indicator:checked{background:#9acdbb;border:2px solid #587e70}
QSlider::groove:horizontal{height:3px;background:#41454d;border-radius:1px}QSlider::handle:horizontal{width:12px;background:#b1d7c9;border-radius:6px;margin:-5px 0}QSlider::sub-page:horizontal{background:#9acdbb}
QTableWidget{background:#18191c;border:0;selection-background-color:#293f37;selection-color:#e8f0ec}QTableWidget::item{padding:5px 2px;border:0;border-bottom:1px solid #292c31}
QHeaderView::section{background:#18191c;color:#8e949f;padding:10px 2px;border:0;border-bottom:1px solid #3a3d45;font-size:11px}
QSplitter::handle{background:#18191c;width:1px}
QScrollBar:vertical{background:#18191c;width:7px;margin:0}QScrollBar::handle:vertical{background:#48505a;border-radius:3px;min-height:24px}QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical{height:0}
QToolTip{background:#30343b;color:#e4e5e8;border:1px solid #535760;padding:8px}
QPlainTextEdit{background:#202226;border:1px solid #3a3d45;border-radius:3px}
QProgressBar{border:0;background:#30343b;text-align:left}QProgressBar::chunk{background:#9acdbb}
"""

def main():
    app=QApplication(sys.argv);app.setStyle('Fusion');app.setStyleSheet(STYLE)
    from workspace_ui import Workspace
    try:window=Explorer(sys.argv[1]) if len(sys.argv)>1 else Workspace()
    except Exception as e:QMessageBox.critical(None,'Could not open dataset',str(e));return 1
    window.show();return app.exec_()
if __name__=='__main__':sys.exit(main())
