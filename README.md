# 彩色圖像處理系統 1.3.0

Windows 桌面應用程式，使用 PyQt5、NumPy 和 Pillow。可以調整色調、飽和度與亮度，並比較同一張圖片在 RGB、CMYK、HSI 和 YCrCb 中的各個通道。

**[下載 Windows 64 位元便攜版（ZIP，約 33 MB）](https://github.com/chenyanyanchen09-stack/color-image-studio/releases/download/v1.3.0/ColorImageStudio-1.3.0-Windows-x64.zip)** · [版本說明與 SHA-256](https://github.com/chenyanyanchen09-stack/color-image-studio/releases/tag/v1.3.0)

解壓縮後雙擊 `ColorImageStudio.exe` 即可啟動，無需安裝 Python。此版本未簽署程式碼。

## 20 秒操作演示

調整湖景的色調、飽和度與亮度，拖動分界線比較原圖，再切換到 YCrCb 多通道預覽並匯出 PNG。[觀看高清 MP4](https://github.com/chenyanyanchen09-stack/color-image-studio/releases/download/v1.3.0/ColorImageStudio-demo.mp4)

![調色、分界比較、YCrCb 多通道預覽與 PNG 匯出](demo.gif)

## 從原始碼執行

在 Windows 的 PowerShell 中，進入專案目錄。建議使用 64 位元 Python 3.13。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

### 打包 Windows 程式

以安裝專案依賴的同一個 Python 執行下列指令。版本資訊與圖示由 `studio.spec` 及 `studio.ico` 提供。

```powershell
.\.venv\Scripts\python.exe -m pip install PyInstaller==6.22.3
.\.venv\Scripts\python.exe -m PyInstaller --noconfirm studio.spec
```

`dist` 會產生可獨立執行的 `彩色图像处理系统-优化版.exe`。支援 PNG、JPEG、BMP、TIFF 和 WebP。

## 操作

1. 點選原圖旁的「打开图片」載入 PNG、JPEG、BMP、TIFF 或 WebP。
2. 選擇色彩空間。「分離」以灰階顯示單一通道，「合併」可關閉指定分量，「多通道預覽」並排顯示各分量。
3. 調整滑桿，使用直方圖、放大鏡或分界比較檢查效果。可設定裁切比例、復原操作，或按「浮窗」分離操作面板。透明區域以棋盤格顯示。
4. 用 Ctrl+滾輪或 Ctrl+加減鍵在 60% 到 180% 之間縮放整頁，編輯器與專案庫共用縮放比例。Ctrl+0 恢復 100%，「適配窗口」讓頁面符合可用空間。
5. 開啟自動儲存後，返回專案庫、切換圖片或關閉視窗時會儲存修改。專案保留原圖和參數，預設位置為文件資料夾下的「彩色图像处理项目」。匯出支援 PNG、JPEG 和 BMP。多通道預覽預設匯出完整調色圖。
6. 專案庫按需載入封面。匯出資料夾 ZIP 後可從「恢復 ZIP」匯入，最多 5,000 個項目及 2 GiB 解壓資料。調色與通道合併的裁剪像素數分別顯示。

## 實作與驗證

[設計與測試紀錄](DESIGN.md) 說明色彩轉換、預覽、專案儲存和測試結果。執行下列指令會開啟測試視窗，自動生成樣圖，並將截圖、匯出圖和測試紀錄寫入終端顯示的暫存目錄。

```powershell
.\.venv\Scripts\python.exe tests\test_gui.py
```

執行 `.\.venv\Scripts\python.exe tests\test_regressions.py` 可檢查自動儲存、透明圖片、預覽更新、異常輸入、專案修復、快取淘汰、分段縮圖、調色精度與整頁縮放。

執行 `.\.venv\Scripts\python.exe tests\benchmark.py` 可測量預覽與封面載入時間，並驗證合成樣圖的預覽及全部 8 位元 RGB 顏色的往返轉換。

## 授權

[GNU GPL v3](LICENSE)（GPL-3.0-only）。
