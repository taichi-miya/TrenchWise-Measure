# TrenchWise Measure

**SEM 上面像の溝幅を自動で測るツールです。**
画像のフォルダを入れるだけで、スケールバーを読み、溝をすべて見つけ、溝の長さ方向に沿って幅をピクセル以下の精度で測ります。照射前と照射後の画像では、同じ溝どうしを対応づけて幅の変化も出します。

[English README](README.md)

![照射前後の例: 2 枚の画像で同じ 3 本の溝を対応づけたところ](docs/images/example_pair.png)

もともとはイオン照射で FIB 溝が閉じていく様子（照射誘起流動）を測るために作りました。グレーの SEM 像に写る、まっすぐで細長く、周りより暗い溝やスリットなら測れます。

## できること

| | |
|---|---|
| **前処理なし** | 回転・切り抜き・クリックは不要です。どの向きの溝でも自動で見つけ、1 枚に何本あっても測ります。 |
| **スケールは画像から読む** | スケールバーを探し、数値（`5.00µm`、`50.0µm` など）を OCR で読みます。日立 TM4000Plus のような目盛り型（点の列）は、点の中心どうしの間隔で測ります。読みが割れたときは使わずに「要確認」にします。 |
| **ピクセル以下の境界** | 溝の向きに垂直な断面で 0.1 µm ごとに幅を測るので、傾いた溝でも幅を大きく見積もりません。 |
| **どれを溝とするかは本人が決める** | 候補はすべて表に出ます。ほかの溝の内側にある候補（側壁の中のスリットなど）は最初は不採用で、クリック 1 回で採用を切り替えられます。 |
| **照射前後の対応** | 名前に `unirr`・`irrd` を含むファイルを自動で組にし、溝の並び方を重ね合わせて同じ溝どうしを対応させます（回転・ずれ・少しの倍率差は許容）。決めきれない・見つからないときは印を付け、黙って組にはしません。 |
| **デスクトップ版とコマンド版** | Windows のデスクトップアプリ（日本語／英語）と、スクリプトや AI から呼べる JSON 出力のコマンド版があります。 |

## 入れ方

### Windows アプリ（Python 不要）

1. [Releases](../../releases) から `TrenchWise-<版>-win64.zip` をダウンロードし、好きな場所に展開します。
2. `TrenchWise.exe` を起動します。文字読み取り用の Tesseract OCR も同梱しています。

コード署名をしていないので、初回は Windows SmartScreen の警告が出ることがあります（「詳細情報」→「実行」）。

### ソースから（Python 3.10 以上）

```bash
git clone https://github.com/taichi-miya/TrenchWise-Measure.git
cd TrenchWise-Measure
python -m venv .venv
.venv\Scripts\activate
pip install -e .
```

スケールを自動で読むには [Tesseract OCR](https://github.com/UB-Mannheim/tesseract/wiki) を入れてください（または環境変数 `TESSERACT_CMD` に `tesseract.exe` の場所を指定）。入れない場合は、バーの長さを手で入力します。

デスクトップ版は `trenchwise-gui`（または `pythonw TrenchWise.pyw`）で起動します。`pwsh -File tools\make_shortcut.ps1` で、溝アイコンのショートカットをデスクトップに作れます。

## デスクトップ版の使い方

1. **📂 フォルダを開く** で SEM 画像（png／jpg／tif）のフォルダを選びます。解析は並列で、10 枚なら数秒です。
2. 重ね絵を確認します。緑の枠は採用した溝、赤は要確認、灰色は不採用の候補です。マウスホイールで拡大縮小、ドラッグで移動、ダブルクリックで全体表示です。
3. **溝の候補の表** — 「採用」列をクリックして真の溝を選びます。「自動の選び方に戻す」で最初の状態に戻ります。
4. **スケール** — 検出したバーを黄色い線で表示します。その長さが何 µm かを入れて「適用」を押します。バーが見つからないときは「✏ バーを手で引く」を押し、画像上のバーを端から端までドラッグします。
5. **照射前後の表** — 「照射後の溝」をダブルクリックすると対応を付け替えられます。行を選ぶと 2 枚を並べて表示します。名前が `unirr`／`irrd` でないファイルは「2 枚を手動で組にする」で組にします。
6. **💾 結果を保存** で、CSV・重ね絵・確認用の一覧ページ（`index.html`）・PDF レポートを書き出します。

言語はメニューの「言語 / Language」で切り替えます。

## コマンド版

```bash
trenchwise examples --json                 # 結果を JSON で標準出力へ（ファイルは作らない）
trenchwise 画像フォルダ --out 結果フォルダ   # CSV・重ね絵・index.html・PDF
python -m trenchwise --help                # インストールせずに使う場合
```

| オプション | 意味 |
|---|---|
| `--json` | 結果を JSON で出す（スケール、全候補と採用、幅、照射前後の d）。 |
| `--out フォルダ` | `sections.csv`・`summary.csv`・`pairs.csv`・`results.json`・`overlays/`・`pairs/`・`index.html`・`report.pdf` を書き出す。 |
| `--select 画像名:1,3` | その画像で採用する溝を指定（画像ごとに繰り返し可）。省略時は入れ子でない候補をすべて採用。 |
| `--all-candidates` | 入れ子も含めて全候補を採用。 |
| `--bar-um 50` | 検出したスケールバーの長さ [µm]（バーが見つかった全画像に使う）。 |
| `--um-per-px 0.05` | 全画像の µm/px を指定。 |
| `--method midlevel\|otsu` | 境界の決め方（下記）。既定は `midlevel`。 |
| `--lang ja\|en` | `index.html` の言語。 |

画像ファイル・フォルダ・ZIP を混ぜて渡せます。

## 溝幅の定義

SEM 上面像の溝は、暗い底と、その両側の明るい縁（エッジ効果）からなります。溝の向きに垂直な断面ごとに、次のどちらかで境界を決めます。

- **中間レベル法（`midlevel`・既定）** — 溝中央の暗さと、その側の縁の明るさのちょうど中間の明るさを、中心から外へ最初に横切る位置を境界とします（線形補間でピクセル以下）。しきい値の設定に左右されません。
- **Otsu しきい値法（`otsu`）** — 溝の周りの Otsu しきい値（＋任意の補正）を横切る位置を境界とします。しきい値で測る方法と比べるために残しています。

CSV には両方の幅を必ず出します。統計では、溝の両端の丸まりを除くため、有効な断面を両端から 5 % ずつ捨てて平均 ± 標準偏差を出します。境界が見つからない断面、ノイズに対して明暗差が小さい断面、前後の断面から大きく外れた断面は印を付けて除きます。

**照射前後:** `d = (w₁ − w₂) / 2` は側壁 1 枚あたりの前進量です（`w₁` が照射前、`w₂` が照射後の幅）。

## 出力の列

`sections.csv`（断面ごと）: `image_name, s_um, width_um, width_px, x_px, y_px, left_x_px, left_y_px, right_x_px, right_y_px, quality_flag, um_per_px, bar_px, groove_roi, scale_roi, width_um_midlevel, width_um_otsu, width_px_midlevel, width_px_otsu, angle_deg, edge_method, contrast, groove_id, scale_source`
（`quality_flag`: 0 正常、1 境界なし、2 外れ値、3 低コントラスト）

`summary.csv`（採用した溝ごと）と `pairs.csv`（`w1_um, w2_um, d_um, d_over_w1, warning`）。

## 制限

- グレーの SEM 上面像に写る、まっすぐで細長く、周りより暗い溝向けです。曲がった形・粒子・カラー画像にはまだ対応していません。
- 珍しい書体のスケール表記は OCR で読めないことがあります。そのときはバーの長さを入力してもらいます。
- 片側の壁しか見えない断面（大きく傾けた観察）は「暗い部分」の境界があいまいになり、たいてい「要確認」になります。

## 開発

```bash
pip install -e .[dev]
pytest                                  # 合成画像のテスト
set TRENCHWISE_SAMPLE_DIR=...           # 任意: 手元の実画像でのテストも走らせる
python tools/make_examples.py           # examples/ を作り直す
pwsh -File tools/build_exe.ps1          # Windows アプリを作る（PyInstaller・Tesseract 同梱）
```

## 引用

論文などで使った場合は引用をお願いします（`CITATION.cff` を参照）。

## ライセンス

MIT（`LICENSE` を参照）。Windows アプリには [Tesseract OCR](https://github.com/tesseract-ocr/tesseract)（Apache-2.0）を同梱しており、そのライセンス文も配布物に含めています。
