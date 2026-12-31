import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from main import *
from colors import adjust, merge
from time import monotonic
from PyQt5.QtTest import QTest
import tempfile
root=Path(tempfile.mkdtemp(prefix='图像处理测试_'))
print('本次测试结果目录', root)
src,shots,out=[root/n for n in ['原图','对比截图','处理结果']]
for folder in [src,shots,out]:
    folder.mkdir(parents=True,exist_ok=True)
from fixtures import generate
generate(src)
qt.QApplication.setAttribute(Qt.AA_DontUseNativeDialogs)
app=qt.QApplication([])
tmp=tempfile.TemporaryDirectory(dir=root)
view=StudioWindow(tmp.name)
w=view.studio
view.show()
view.activateWindow()
app.processEvents()
def consent():
    box=app.activeModalWidget()
    if box and isinstance(box,Sheet):
        for b in box.findChildren(qt.QPushButton):
            if b.text()=='放弃更改': b.click();return
timer=core.QTimer()
timer.timeout.connect(consent)
timer.start(50)
def dialog(button,path,fmt=None):
    def fill():
        box=app.activeModalWidget()
        if fmt:
            box.setOption(qt.QFileDialog.DontConfirmOverwrite)
            box.selectNameFilter(fmt)
        box.findChild(qt.QLineEdit,'fileNameEdit').setText(str(path.resolve()))
        box.accept()
    core.QTimer.singleShot(300,fill)
    button.click()
def load(name):
    path=src/name
    dialog(w.open_button,path)
    assert np.array_equal(w.original,np.asarray(Image.open(path)))
    print(name,flush=True)
load('色卡.png')
records=['# 彩色图像处理系统测试记录','','测试图由 fixtures.py 生成。使用 PyQt5 窗口及 Qt 文件对话框自动操作，截图为完整窗口。','','|编号|原图|操作|验证结果|','|---|---|---|---|']
def wait_preview():
    deadline = monotonic() + 15
    while w.timer.isActive() or w.settle_timer.isActive() or w.preview_queue.active:
        assert monotonic() < deadline, "预览超时"
        QTest.qWait(10)
    app.processEvents()

def capture(name,note):
    wait_preview()
    data=w.process(w.original)
    preview=thumbnail(Image.fromarray(data))
    assert w.after.source.toImage().convertToFormat(gui.QImage.Format_RGB888)==gui.QImage(preview.tobytes(),preview.shape[1],preview.shape[0],preview.shape[1]*3,gui.QImage.Format_RGB888)
    stem=f'{len(records)-5:02d}_{name}'
    assert view.grab().save(str(shots/(stem+'.png')))
    records.append(f'|{stem}|{w.info.text().split()[0]}|{name}|{note}|')
    return data
for space,names in SPACES.items():
    w.reset()
    w.space.button(list(SPACES).index(space)).click()
    w.mode.button(1).click()
    for j,name in enumerate(names):
        w.channel.button(j).click()
        gray=capture(space+'_'+name,'三通道灰度一致')
        assert np.all(gray==gray[:,:,:1])
        if space=='RGB': assert np.array_equal(gray[:,:,0],w.original[:,:,j])
        if space=='CMYK' and j==3: assert np.array_equal(gray[:,:,0],255-w.original.max(axis=2))
        if space=='HSI' and j==2: assert np.array_equal(gray[:,:,0],np.rint(w.original.mean(axis=2)))
        if space=='YCrCb' and not j: assert gray[50,50,0]==76
    w.mode.button(0).click()
    assert np.array_equal(capture(space+'_全部合并','逐像素一致，最大误差 0'),w.original)
    w.checks[1].click()
    changed=capture(space+'_移除'+names[1],'画面发生变化')
    assert np.any(changed!=w.original)
    if space=='RGB': assert not changed[:,:,1].any()
load('色相渐变.bmp')
for j,name,value in [(0,'色调+120度',120),(1,'饱和度-100%',-100),(2,'亮度-30%',-30)]:
    w.reset()
    w.sliders[j].setValue(value)
    data=capture(name,['红色转为绿色','去色后三通道相等','平均亮度下降'][j])
    if j==0: assert data[0,0].tolist()==[0,255,0]
    if j==1: assert np.all(data==data[:,:,:1])
    if j==2: assert data.mean()<w.original.mean()
w.reset()
assert np.array_equal(capture('恢复原图','逐像素一致'),w.original)
load('彩色渐变.jpg')
for slider,v in zip(w.sliders,[25,15,8]):slider.setValue(v)
data=capture('综合调色','色调 +25°，饱和度 +15%，亮度 +8%')
for ext,fmt in [('png','PNG (*.png)'),('bmp','BMP (*.bmp)'),('jpg','JPEG (*.jpg)')]:
    path=out/('彩色渐变_综合调色.'+ext)
    dialog(w.save_button,path,fmt)
    saved=np.asarray(Image.open(path))
    assert saved.shape==data.shape
    diff=np.abs(saved.astype(int)-data)
    if ext!='jpg':assert not diff.any()
    records.append(f'|导出 {ext.upper()}|彩色渐变.jpg|保存并重新解码|2400 × 1600，平均绝对误差 {diff.mean():.3f}|')
dialog(w.open_button,out/'彩色渐变_综合调色.png')
assert np.array_equal(w.original,data)
records.append('|重新打开|综合调色 PNG|应用内重新载入|逐像素一致|')



# 多通道预览与单通道显示逐像素对照
load('色卡.png')
w.mode.button(2).click()
for space, names in SPACES.items():
    w.space.button(list(SPACES).index(space)).click()
    wait_preview()
    assert w.results.currentIndex() == 1
    assert w.save_button.text() == '导出完整调色图'
    assert [title.text() for title, image in w.tiles][:len(names)] == names
    for index, (_, image) in enumerate(w.tiles):
        expected = w.thumbnail
        if index < len(names):
            gray = pixels(split(w.thumbnail, space)[index])
            expected = np.repeat(gray[:, :, None], 3, axis=2)
        actual = image.source.toImage().convertToFormat(gui.QImage.Format_RGB888)
        height, width = expected.shape[:2]
        assert actual == gui.QImage(expected.tobytes(), width, height, width*3,
                                    gui.QImage.Format_RGB888)
    stem = f'{len(records)-9:02d}_{space}_多通道预览'
    assert view.grab().save(str(shots/(stem+'.png')))
    records.append(f'|{stem}|色卡.png|多通道预览|各分量与单通道结果一致|')
    print(stem, flush=True)
w.space.button(2).click()
w.sliders[0].setValue(120)
wait_preview()
assert w.tiles[-1][1].source.toImage().pixelColor(50, 50).getRgb()[:3] == (0, 255, 0)
path = out/'多通道预览_彩色结果.png'
dialog(w.save_button, path, 'PNG (*.png)')
assert np.array_equal(np.asarray(Image.open(path)), adjust(w.original, 120, 0, 0))
load_result = w.open_button
dialog(load_result, path)
assert w.mode.checkedId() == 0 and w.results.currentIndex() == 0
assert np.array_equal(w.original, np.asarray(Image.open(path)))
records.append('|多通道保存|色卡.png|色调 +120°，保存彩色图并重新打开|原尺寸，逐像素一致|')
# 分离后仍使用同一组控件，关闭浮窗时回到主窗口。
w.space.button(1).click()
w.mode.button(2).click()
w.values[0].setValue(25)
wait_preview()
width = w.before.width()
w.detach_panel()
QTest.qWait(120)
assert w.toolbox.isVisible() and w.before.width() > width
w.values[1].setValue(15)
wait_preview()
assert w.tiles[0][1].source is not None
w.attach_button.click()
QTest.qWait(250)
QTest.qWait(120)
assert w.before.width() == width and w.values[1].value() == 15
w.detach_panel()
w.toolbox.close()
QTest.qWait(120)
assert w.panel.parent() is w.editor and w.mode.checkedId() == 2
assert w.space.checkedId() == 1 and w.values[0].value() == 25
records.append('|面板分离与合并|色卡.png|分离后调色，合并及关闭浮窗|预览扩展，参数与模式保留|')
for path in sorted(src.glob('*.png')):
    if path.name == '色卡.png':
        continue
    with Image.open(path) as image:
        rgb = np.asarray(image.convert('RGB'))
    for space in SPACES:
        result = merge(split(rgb, space), space)
        error = np.abs(result.astype(np.int16) - rgb).max()
        assert error == 0
    records.append(f'|往返转换|{path.name}|四种空间全部分量合并|最大通道误差 0|')
w.reset()
assert w.load_file(src / '宽幅色块.png')
w.set_ratio('1:1')
assert w.frame.shape == (816, 816, 3)
assert np.array_equal(w.frame, w.original[:, 320:1136])
w.set_ratio(None)
for slider, value in zip(w.sliders, (25, 15, 8)):
    slider.setValue(value)
w.split_button.click()
wait_preview()
assert w.after.original is not None
assert view.grab().save(str(shots / '31_宽幅色块分界对比.png'))
records.append('|31_宽幅色块分界对比|宽幅色块.png|色调 +25°，饱和度 +15%，亮度 +8%|分界对比与居中裁切通过|')
view.hide()
w.folder_menu.watcher.removePaths(w.folder_menu.watcher.directories())
tmp.cleanup()
(root/'测试记录.md').write_text('\n'.join(records),encoding='utf8')


