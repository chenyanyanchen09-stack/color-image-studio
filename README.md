# 彩色圖像處理系統

Windows 桌面應用程式，使用 PyQt5、NumPy 和 Pillow。可以調整色調、飽和度與亮度，並比較同一張圖片在 RGB、CMYK、HSI 和 YCrCb 中的各個通道。

![合成色卡的 YCrCb 多通道預覽，右側顯示三個分量與調色結果](preview.png)

## 執行

在 Windows 的 PowerShell 中，進入專案目錄。建議使用 64 位元 Python 3.13。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

## 操作

1. 點選原圖旁的「＋」載入 PNG、JPEG、BMP、TIFF 或 WebP。
2. 選擇色彩空間。「分離」以灰階顯示單一通道，「合併」可關閉指定分量，「多通道預覽」並排顯示各分量。
3. 調整滑桿，使用直方圖、放大鏡或分界比較檢查效果。可設定裁切比例、復原操作及拆分操作面板。
4. 儲存專案可保留原圖和參數，預設位置為文件資料夾下的「彩色图像处理项目」。匯出支援 PNG、JPEG 和 BMP。多通道預覽預設匯出完整調色圖。

## 實作與驗證

[設計與測試紀錄](DESIGN.md) 說明色彩轉換、預覽、專案儲存和測試結果。執行下列指令會開啟測試視窗，自動生成樣圖，並將截圖、匯出圖和測試紀錄寫入終端顯示的暫存目錄。

```powershell
.\.venv\Scripts\python.exe tests\test_gui.py
```

## 授權

[GNU GPL v3](LICENSE)（GPL-3.0-only）。
