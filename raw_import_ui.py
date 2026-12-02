"""Raw recording import dialog; processing runs outside the UI process."""
import json,os,signal,subprocess,sys,tempfile,time
from pathlib import Path
from PyQt5.QtCore import QThread,pyqtSignal
from PyQt5.QtWidgets import QDialog,QVBoxLayout,QHBoxLayout,QFormLayout,QLineEdit,QPushButton,QFileDialog,QPlainTextEdit,QLabel,QProgressBar,QMessageBox,QSpinBox,QCheckBox,QTableWidget,QTableWidgetItem,QHeaderView
ROOT=Path(__file__).resolve().parent

class Job(QThread):
    line=pyqtSignal(str);completed=pyqtSignal(bool,str)
    def __init__(self,python,config):super().__init__();self.python=python;self.config=config;self.process=None;self.cancelled=False
    def cancel(self):
        self.cancelled=True
        if self.process and self.process.poll() is None:
            try:os.killpg(self.process.pid,signal.SIGTERM)
            except ProcessLookupError:pass
    def run(self):
        try:
            with tempfile.TemporaryDirectory(prefix='nucleo-job-') as temp:
                config=Path(temp)/'config.json';config.write_text(json.dumps(self.config))
                self.process=subprocess.Popen([self.python,'-u',str(ROOT/('screening.py' if self.config.get('screening') else 'process_raw.py')),str(config)],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,start_new_session=True)
                if self.cancelled:self.cancel()
                log=[]
                for line in self.process.stdout:log.append(line);self.line.emit(line.rstrip())
                code=self.process.wait();out=Path(self.config['output'])
                if out.is_dir():(out/'processing.log').write_text(''.join(log))
                self.completed.emit(code==0 and not self.cancelled,'Canceled' if self.cancelled else ('Completed' if code==0 else 'Processing failed. Check the log.'))
        except Exception as e:self.completed.emit(False,str(e))

class RawImportDialog(QDialog):
    def __init__(self,parent=None,input_path=None):
        super().__init__(parent);self.setWindowTitle('MiniAn analysis · MiniCalcium Trace');self.resize(1050,850);self.job=None;self.result_path=None
        layout=QVBoxLayout(self);form=QFormLayout();layout.addLayout(form)
        self.fields={}
        defaults={'input':str(input_path or ''),'output':str(ROOT/'recordings'/time.strftime('%Y%m%d-%H%M%S')),'python':str(Path.home()/'anaconda3/envs/minian/bin/python')}
        for key,label in [('input','Video folder'),('output','Save results to'),('python','Python with MiniAn')]:
            row=QHBoxLayout();edit=QLineEdit(defaults[key]);self.fields[key]=edit;row.addWidget(edit);btn=QPushButton('Choose…');btn.clicked.connect(lambda checked=False,k=key:self.choose(k));row.addWidget(btn);form.addRow(label,row)
        self.pattern=QLineEdit(r'msCam[0-9]+\.avi$');form.addRow('File names (regular expression)',self.pattern)
        self.workers=QSpinBox();self.workers.setRange(1,8);self.workers.setValue(2);form.addRow('Workers',self.workers)
        self.memory=QLineEdit('2GB');form.addRow('Memory per worker',self.memory)
        layout.addWidget(QLabel('MiniAn parameters · JSON overrides (optional)'))
        from screening import defaults as parameter_defaults
        self.parameters=QPlainTextEdit(json.dumps(parameter_defaults(),indent=2));self.parameters.setMaximumHeight(100);layout.addWidget(self.parameters)
        self.screen=QCheckBox('Compare configurations before recommending a result');self.screen.setChecked(True);layout.addWidget(self.screen)
        sweep=QPushButton('Include all catalog alternatives');sweep.clicked.connect(self.full_search);layout.addWidget(sweep);self.sweep=sweep
        self.trials=QSpinBox();self.trials.setRange(1,500);self.trials.setValue(59);form.addRow('Maximum full analyses',self.trials)
        self.coverage=QTableWidget();self.coverage.setColumnCount(4);self.coverage.setHorizontalHeaderLabels(['Stage / parameter','Initial value','Alternatives','Status']);self.coverage.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents);self.coverage.horizontalHeader().setStretchLastSection(True);self.coverage.setEditTriggers(QTableWidget.NoEditTriggers);layout.addWidget(self.coverage)
        self.parameters.textChanged.connect(self.show_catalog);self.show_catalog()
        note=QLabel('A full search can take hours. Each trial analyzes all videos and preserves its results. The limit includes the baseline. The search compares reconstructions; the recommendation requires cell review. Criterion: reconstruction error on held-out pixels with a complexity penalty (lower is better). Structural methods and resources stay fixed during the search but can be edited above.');note.setWordWrap(True);layout.addWidget(note)
        self.progress=QProgressBar();layout.addWidget(self.progress);self.status=QLabel('Choose videos to get started.');self.status.setWordWrap(True);layout.addWidget(self.status)
        self.log=QPlainTextEdit();self.log.setReadOnly(True);self.log.setMaximumBlockCount(2000);layout.addWidget(self.log,1)
        buttons=QHBoxLayout();self.start=QPushButton('Process videos');self.start.clicked.connect(self.begin);buttons.addWidget(self.start);self.cancel=QPushButton('Cancel');self.cancel.clicked.connect(self.cancel_job);self.cancel.setEnabled(False);buttons.addWidget(self.cancel);self.open=QPushButton('Open result');self.open.setEnabled(False);self.open.clicked.connect(self.accept);buttons.addWidget(self.open);layout.addLayout(buttons)
    def choose(self,key):
        value=QFileDialog.getOpenFileName(self,'Choose Python',str(Path.home()))[0] if key=='python' else QFileDialog.getExistingDirectory(self,'Choose folder',self.fields[key].text() or str(Path.home()))
        if value:self.fields[key].setText(value)
    def begin(self):
        try:
            import re
            cfg={k:e.text().strip() for k,e in self.fields.items()};python=cfg.pop('python');cfg.update(pattern=self.pattern.text(),workers=self.workers.value(),memory=self.memory.text(),parameters=json.loads(self.parameters.toPlainText()),screening=self.screen.isChecked(),screen_trials=self.trials.value());re.compile(cfg['pattern'])
            if not isinstance(cfg['parameters'],dict):raise ValueError('Parameters must be a JSON object')
            if not Path(cfg['input']).is_dir():raise ValueError('Choose a valid video folder')
            if not Path(python).is_file():raise ValueError('Select the Python executable from your MiniAn environment')
            if Path(cfg['output']).exists() and any(Path(cfg['output']).iterdir()):raise ValueError('The output must be a new or empty folder')
            if not any(p.is_file() and re.search(cfg['pattern'],p.name) for p in Path(cfg['input']).iterdir()):raise ValueError('No files match the pattern')
        except Exception as e:QMessageBox.warning(self,'Check import settings',str(e));return
        self.output_path=Path(cfg['output']);self.result_path=self.output_path/'dataset.json';self.log.clear();self.progress.setValue(0);self.start.setEnabled(False);self.open.setEnabled(False);self.cancel.setEnabled(True)
        self.screen.setEnabled(False);self.parameters.setEnabled(False);self.trials.setEnabled(False);self.sweep.setEnabled(False)
        self.job=Job(python,cfg);self.job.line.connect(self.receive);self.job.completed.connect(self.finished);self.job.start()
    def receive(self,line):
        if line.startswith('NUCLEO_PROGRESS '):
            _,value,status=line.split(' ',2);self.progress.setValue(int(value));self.status.setText(status)
        else:self.log.appendPlainText(line)
    def full_search(self):
        from screening import catalog
        try:self.trials.setValue(1+sum(len(row['candidates']) for row in catalog(json.loads(self.parameters.toPlainText()))))
        except Exception as exc:QMessageBox.warning(self,'Invalid parameters',str(exc))
    def show_catalog(self,rows=None):
        from screening import catalog
        try:rows=rows or catalog(json.loads(self.parameters.toPlainText()))
        except Exception:return
        self.coverage.setRowCount(len(rows))
        for i,row in enumerate(rows):
            for j,value in enumerate([row['group']+'.'+row['key'],json.dumps(row['value']),json.dumps(row['candidates']),row['status']]):
                self.coverage.setItem(i,j,QTableWidgetItem(value))
    def finished(self,ok,message):
        self.screen.setEnabled(True);self.parameters.setEnabled(True);self.trials.setEnabled(True);self.sweep.setEnabled(True)
        report=self.output_path/'screening.json'
        if report.is_file():
            try:
                data=json.loads(report.read_text());self.show_catalog(data['coverage'])
                if not ok:
                    data['state']='cancelled' if self.job.cancelled else 'failed';report.write_text(json.dumps(data,indent=2,ensure_ascii=False))
                if ok and data.get('selected_dataset'):
                    self.result_path=Path(data['selected_dataset'])
                    self.parameters.setPlainText(json.dumps(data['parameters'],indent=2));self.show_catalog(data['coverage'])
                    message='Recommendation ready. Review the result in the viewer. Report: '+str(report)
                self.log.appendPlainText('Report: '+str(report))
            except Exception as exc:ok=False;message=str(exc)
        self.status.setText(message);self.cancel.setEnabled(False);self.start.setEnabled(True);self.open.setEnabled(ok and self.result_path.is_file())
    def cancel_job(self):
        if self.job:self.status.setText('Canceling…');self.job.cancel()
    def reject(self):
        if self.job and self.job.isRunning():self.cancel_job();return
        super().reject()
    def closeEvent(self,event):
        if self.job and self.job.isRunning():self.cancel_job();event.ignore()
        else:event.accept()
