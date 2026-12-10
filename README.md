# CATC Cirrus SR22 (JA71MA) 3Dモデル・2Dアニメ・フライトシミュレーター・ペーパークラフト

航空大学校（CATC）の練習機 **Cirrus SR22（JA71MA）** を題材とした、Blender 3Dモデル、2Dアニメ調離着陸スタジオ、単一HTMLリアル地形フライトシミュレーター、およびA4ペーパークラフト一式をまとめたリポジトリです。

## ディレクトリ構成

- **`cirrus_sr22_catc/`**
  - Blender 3D機体モデル（`cirrus_sr22_ja71ma.blend`）、再現用Pythonスクリプト（`scripts/01_airframe.py` 〜 `04_environment_lighting.py`）、機体リバリー・航空大学校エンブレム等のテクスチャ（`textures/`）、およびレンダリング画像（`renders/`）。
- **`sr22_anime_studio/`**
  - ブラウザ上で動作する2Dアニメ調の離着陸アニメーションスタジオ（`index.html`）。宮崎空港（RJFM）・仙台空港（RJSS）・帯広空港（RJCB）の離陸/着陸シーンをカメラ設定・アニメ表現付きで再生し、MP4/WebM動画やPNG静止画として書き出しできます。
- **`sr22_flight_sim/`**
  - 1つのHTMLファイルで動作する2Dアニメ風 3D地形フライトシミュレーター（`sr22_flight_sim.html`）。`src/` 配下のモジュールから `build_single_html.py` により単一HTMLへビルドされます。
  - 宮崎空港 RWY 09 出発地点を初期位置とし、国土地理院 航空写真・標準地図／Esri World Imagery／OpenStreetMap と国土地理院 `dem_png`（国外は AWS Terrarium DEM）による3D標高起伏上で自由に操縦・カメラ調整できます。
- **`sr22_papercraft_viewer.html`**
  - GitHub Pages・スマートフォン対応の単一HTML 3Dペーパークラフト段階組立ビューア（`sr22_papercraft_scale/scripts/03_build_papercraft_viewer.py` で生成）。1:40スケール高剛性骨格版（全25段階）とデフォルメ版（全18段階）を切り替え、1段階ずつの進捗・差込スライド・透視モード・自由回転拡大縮小に対応しています。
- **`sr22_papercraft/`**
  - デフォルメ仕様の Cirrus SR22（JA71MA）A4ペーパークラフト展開図PDF（`sheets/SR22_JA71MA_Papercraft_A4_Sheets.pdf`）、日本語組立説明書（`sheets/SR22_JA71MA_Papercraft_Manual_JP.pdf` / `manual_jp.html`）、Blenderソース（`sr22_deformed_papercraft.blend`）およびプレビュー画像（`renders/`）。
- **`sr22_papercraft_scale/`**
  - 実機プロポーション準拠（スケールファセット）仕様の A4ペーパークラフト展開図PDF（`sheets/SR22_JA71MA_ScaleFacet_A4_Sheets.pdf`）、日本語組立説明書（`sheets/SR22_JA71MA_ScaleFacet_Manual_JP.pdf` / `manual_jp.html`）、Blenderソース（`sr22_scale_facet_papercraft.blend`）およびプレビュー画像（`renders/`）。
