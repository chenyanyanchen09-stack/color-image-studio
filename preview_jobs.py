"""预览按参数合并，工作线程仅处理图像，主线程接收完成信号并更新界面。"""
from threading import Event

from PyQt5 import QtCore as core

from image_pipeline import preview_images


class PreviewSignals(core.QObject):
    finished = core.pyqtSignal()


class PreviewJob(core.QRunnable):
    def __init__(self, inputs, signals, cached):
        super().__init__()
        self.inputs = inputs
        self.signals = signals
        self.cached = cached
        self.cancelled = Event()
        self.error = None
        self.result = None

    def isInterruptionRequested(self):
        return self.cancelled.is_set()

    def run(self):
        try:
            if not self.isInterruptionRequested():
                self.result = preview_images(*self.inputs, self)
        except Exception as error:
            self.error = str(error) or type(error).__name__
        finally:
            self.signals.finished.emit()


class PreviewCache:
    """保留一组调色结果、四格图和已请求过的两种直方图。"""
    def __init__(self, source, frame, settings, result):
        self.source = source
        self.frame = frame
        self.settings = settings
        self.image, self.channels, self.names, _, self.clipped = result
        self.histograms = {None: []}

    def matches(self, source, frame, settings):
        return source is self.source and frame is self.frame and settings == self.settings

    def get(self, histogram):
        return self.image, self.channels, self.names, self.histograms[histogram], self.clipped


class PreviewQueue(core.QObject):
    def __init__(self, studio):
        super().__init__(studio)
        self.pool = core.QThreadPool.globalInstance()
        # 任务与队列共同持有信号对象。窗口销毁后 Qt 自动断开接收槽，
        # 仍在收尾的任务可以安全发信号，不依赖窗口或其子对象的寿命。
        self.signals = PreviewSignals()
        self.signals.finished.connect(self.deliver, core.Qt.QueuedConnection)
        self.active = None
        self.pending = None
        self.cache = None

    def is_quick(self, thumbnail):
        return thumbnail is not None and self.active is not None and self.active.inputs[0] is thumbnail

    def cancel(self):
        if self.active is not None:
            self.active.cancelled.set()
        self.pending = None

    def clear(self):
        self.cancel()
        self.cache = None

    def saved_preview(self, source, settings):
        if self.cache and source is self.cache.source and settings == self.cache.settings:
            return self.cache.image
        return None

    def submit(self, *inputs):
        source, frame, _, settings, histogram = inputs
        cached = self.cache if self.cache and self.cache.matches(source, frame, settings) else None
        if cached and histogram in cached.histograms:
            self.cancel()
            self.parent().show_preview(*cached.get(histogram))
            return
        # 松开滑杆时，让同一参数的快速预览先显示，随后接上高质量任务。
        quick = self.parent().quick_thumbnail
        keep_quick = self.is_quick(quick) and (
            source is quick or (frame is not None and self.active.inputs[3] == settings))
        if not keep_quick:
            self.cancel()
        job = PreviewJob(inputs, self.signals, cached)
        if self.active is None:
            self.active = job
            self.pool.start(job)
        else:
            self.pending = job

    @core.pyqtSlot()
    def deliver(self):
        job = self.active
        self.active = self.pending
        self.pending = None
        if self.active is not None:
            self.pool.start(self.active)
        if job.isInterruptionRequested():
            return
        studio = self.parent()
        source, frame, _, settings, histogram = job.inputs
        current = studio.settings()
        if any(settings[key] != current[key] for key in ("mode", "space", "channel", "grid_output")):
            return
        if job.error:
            studio.caption.setText("预览失败")
            studio.caption.setToolTip(job.error)
        elif job.result is not None:
            self.cache = job.cached or PreviewCache(source, frame, settings, job.result)
            self.cache.histograms[histogram] = job.result[3]
            studio.show_preview(*job.result)
