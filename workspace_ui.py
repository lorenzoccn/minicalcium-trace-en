"""Dataset selection and module navigation for the native application."""
import json
from pathlib import Path
from PyQt5.QtWidgets import QMainWindow,QWidget,QVBoxLayout,QHBoxLayout,QLabel,QPushButton,QFileDialog,QMessageBox,QFrame
ROOT=Path(__file__).resolve().parent

class Workspace(QMainWindow):
    def __init__(self):
        super().__init__();self.setWindowTitle('MiniCalcium Trace');self.resize(980,640);self.raw=None;self.dataset=None;self.viewer=None
        body=QWidget();self.setCentralWidget(body);layout=QVBoxLayout(body);layout.setContentsMargins(48,40,48,40);layout.setSpacing(22)
        title=QLabel('MiniCalcium Trace');title.setStyleSheet('font-size:30px;font-weight:600;letter-spacing:-1px');layout.addWidget(title)
        layout.addWidget(QLabel('01  /  Data'))
        row=QHBoxLayout()
        for label,callback in [('Use example data',self.example),('Select videos…',self.choose_raw),('Open processed dataset…',self.choose_dataset)]:
            button=QPushButton(label);button.clicked.connect(callback);row.addWidget(button)
        row.addStretch();layout.addLayout(row)
        self.selection=QLabel('Select a recording or open the example to get started.');self.selection.setWordWrap(True);layout.addWidget(self.selection)
        line=QFrame();line.setFrameShape(QFrame.HLine);layout.addWidget(line)
        layout.addWidget(QLabel('02  /  Workspace'))
        self.analyze=QPushButton('MiniAn analysis  →');self.analyze.clicked.connect(self.open_analysis);layout.addWidget(self.analyze)
        label=QLabel('Process videos, compare parameters and follow the decisions.');label.setWordWrap(True);layout.addWidget(label)
        self.visualize=QPushButton('Neuronal correlations  →');self.visualize.clicked.connect(self.open_viewer);layout.addWidget(self.visualize)
        label=QLabel('Explore cells, activity and associations in the processed dataset.');label.setWordWrap(True);layout.addWidget(label)
        layout.addStretch();self.status=QLabel();self.status.setWordWrap(True);layout.addWidget(self.status);self.refresh()
    def refresh(self):
        self.analyze.setEnabled(self.raw is not None);self.visualize.setEnabled(self.dataset is not None)
        self.status.setText('Videos must be analyzed before opening correlations.' if self.raw and not self.dataset else 'Choose a module. You can return to this screen with your data selection preserved.' if self.dataset else '')
    def example(self):
        self.dataset=ROOT/'dataset.json';data=json.loads(self.dataset.read_text());candidate=Path(data['source']).parent
        self.raw=candidate if candidate.is_dir() and any(candidate.glob('msCam*.avi')) else None
        self.selection.setText('MiniAn example · processed dataset available'+ (' · raw videos available' if self.raw else '\nRaw videos were not found on this computer. Select their folder to analyze them.'));self.refresh()
    def choose_raw(self):
        path=QFileDialog.getExistingDirectory(self,'Select video folder')
        if path:self.raw=Path(path);self.dataset=None;self.selection.setText('Videos · '+path);self.refresh()
    def choose_dataset(self):
        path=QFileDialog.getOpenFileName(self,'Open processed dataset','','MiniCalcium Trace dataset (*.json)')[0]
        if not path:return
        try:
            from app import Dataset
            Dataset(path)
        except Exception as exc:QMessageBox.warning(self,'Invalid dataset',str(exc));return
        self.dataset=Path(path);self.raw=None;self.selection.setText('Processed dataset · '+path);self.refresh()
    def open_analysis(self):
        from raw_import_ui import RawImportDialog
        dialog=RawImportDialog(self,self.raw)
        if dialog.exec_() and dialog.result_path:
            self.dataset=dialog.result_path;self.selection.setText('Analysis result · '+str(self.dataset));self.refresh();self.open_viewer()
    def open_viewer(self):
        try:
            from app import Explorer
            if self.viewer:self.viewer.close()
            self.viewer=Explorer(self.dataset)
            back=QPushButton('← Modules');back.clicked.connect(self.return_home)
            self.viewer.menuBar().setCornerWidget(back);self.viewer.show()
        except Exception as exc:QMessageBox.warning(self,'Could not open',str(exc))
    def return_home(self):
        if self.viewer:self.viewer.close();self.viewer=None
        self.show();self.raise_();self.activateWindow()
    def closeEvent(self,event):
        if self.viewer:self.viewer.close()
        event.accept()
