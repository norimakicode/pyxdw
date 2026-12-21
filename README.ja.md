# pyxdw

DocuWorks 文書（`.xdw`）を読み書きする純 Python ライブラリです。

DocuWorks 本体・XDWAPI・Windows を必要とせず、Python 3.10 以上で動作します。実行時の依存パッケージはありません。個人開発のプロジェクトです。第三者由来の要素は後述の「ライセンス」に記録しています。

> **非公式ライブラリです。** 富士フイルムビジネスイノベーションとは無関係で、同社の承認・サポートを受けていません。DocuWorks は富士フイルムビジネスイノベーション株式会社の登録商標または商標です。ファイル形式は公式 DocuWorks API が書き出したファイルとの比較のみによって調べており、公開しているコードには DocuWorks のソフトウェアを逆コンパイル・逆アセンブルして得たコードやデータを含みません。

English: [README.md](README.md)

## 状況

アルファ版（0.6.0）。[docs/validation.md](docs/validation.md) に挙げたケースについて、公式 DocuWorks API 9.0.11 の出力とバイト単位で照合済みです。
macOS（arm64）および Linux CI（Python 3.10〜3.13）で自動テストを実行しており、Windows の公式 DocuWorks API / Viewer 確認は手動で行っています。

## インストール

```bash
pip install pyxdw
```

GitHub からの直接インストール（`pip install git+https://github.com/norimakicode/pyxdw.git`）や、
ローカルのチェックアウトでの `python -m pip install .` も利用できます。

## 使い方

API は pypdf の命名に合わせています。

```python
from pyxdw import XdwReader, XdwWriter

reader = XdwReader("document.xdw")
print(len(reader.pages), reader.metadata.title)
for page in reader.pages:
    for image in page.images:          # JPEG / G3 / G4 / BMP を再圧縮せずに取り出し
        open(f"p{page.index + 1}_{image.name}", "wb").write(image.data)

with XdwWriter() as writer:
    for page in reversed(reader.pages):
        writer.add_page(page)
    writer.rotate_page(0, 90)
    writer.add_text_annotation(0, 1000, 1000, "確認済み", color=(255, 0, 0))
    writer.add_metadata({"/Title": "報告書"})
    writer.write("output.xdw")
```

コマンドライン: `pyxdw info document.xdw`（ほかに `inventory` `text` `extract` `extract-page` `compact` `select` `delete` `split` `rotate` `merge`）。`inventory` はフォルダ内のXDWをCSVで棚卸しする同梱CLIコマンドです。実行できるサンプルは [examples/](examples/) にあります。

`info --json` は構造情報をJSONで出力し、保存画素数と表示寸法を区別します。入力パスと属性値はJSONに含めず、`--properties` を指定した場合だけ属性値を追加します。

`pyxdw inventory フォルダ > 一覧.csv` はフォルダ内のXDWをCSVで棚卸しします。シンボリックリンクを除外し、既定では実行内の連番だけを付け、パスと発信者情報は空欄にします。`--include-private` でそれらを追加します。`received_at_raw` は時差を推定せず保存値のままです。

`--page`・`--pages` は従来どおり0始まりで、`--page-number`・`--page-numbers` は1始まりです。

`extract` は通常、G3/G4のFAX画像を保存時の向きのTIFFとして出力します。`pyxdw extract fax.xdw 出力フォルダ --apply-rotation` を指定すると、各ページの表示回転を画素に適用して白黒PNGを出力します。90°・270°ではDPIの縦横も交換します。CLI用の任意追加パッケージは `pip install 'pyxdw[image]'` で導入できます。ライブラリ本体の実行時依存パッケージはありません。このオプションはG3/G4の主画像だけに対応し、ページ全体や注釈の描画はしません。プレビュー・文字列・埋め込み画像の副出力は従来どおりです。出力画像には文書の機密情報が含まれ得ます。

パス指定のXDW書き込みは同じフォルダの一時ファイルを完成させてから置き換えます。`extract`・`split` は新しい出力フォルダを完成させてから公開し、既存フォルダへの混在・上書きは拒否します。毎回新しい出力先を指定してください。途中失敗時は既存XDWを維持し、未完成の複数ファイル出力を除去します。呼び出し側が渡したストリームへの書き込みは従来どおりで、原子的ではありません。この保護はDocuWorksとの互換性を証明するものではなく、新しいXDW編集構成には公式API・Viewerによる検証が必要です。

想定されるCLIエラーは1行で表示します。終了コードは成功0、一部失敗した `inventory` 1、引数2、入出力3、形式4、未対応5、展開上限6、書き込み検証失敗7、保護文書8です。

## 機能

- 読み取り: ページ数・サイズ・回転・文書属性・アノテーションとその文字列・ページ画像（読み取り専用の WMF `1+7`・`1+JPEG*+7`・インライン WMF および `JPEG*+7` ページを含む）
- CLIでの確認: `info --json/--properties`、フォルダ単位の `inventory` CSV、1始まりのページ指定
- CLIでの画像抽出: 通常は保存時のTIFF/BMP、指定時はG3/G4 FAXページを正立PNGで出力（Pillowが必要）
- 出力の安全性: 単一XDWは一時ファイルから置き換え、`extract`・`split` は新規フォルダをまとめて公開
- ページ編集: コピー・並べ替え・削除・挿入・文書の結合・回転（検証済みのページ構成のみ。読み取り専用の WMF・`JPEG*+7` ページは編集・回転を拒否）
- アノテーション: テキスト・付箋・矩形の追加、移動、文字列変更、削除（𠮷や絵文字など BMP 外の文字は非対応。回転したテキスト注釈は検証済みの90°・180°・270°の一行文字列変更に対応。回転注釈のフォントサイズ変更は非対応）
- 文書属性: タイトル・ユーザー定義属性
- 非対応: 暗号化・署名付き文書、バインダー（`.xbd`）、描画（レンダリング）、OCR

未検証の結果になる操作はファイルを書かずに `XdwUnsupportedFeatureError` を送出します。詳細は [docs/](docs/) を参照してください。

## 対応形式と公開API

XDW v7・v9・v10の本体を読み取ります。ページ選択・結合・圧縮整理はv7/v10が検証対象です。
v9の書き込みには制限があり、旧世代が残ります。[互換性](docs/compatibility.md)を参照してください。

主なAPIは `pyxdw` からインポートする `XdwReader`、`XdwWriter`、`XdwPage`、
`XdwAnnotation`、`XdwError`、`XdwIndexError`、`XdwUnsupportedFeatureError` です。
`XdwReader` は `pages`・`metadata`・`extract_text()`、ページは `images`・`annotations`・
`extract_text()` を提供します。`XdwWriter` はページ・注釈編集、`add_metadata()`、`write()`
を提供し、`write()` の戻り値は `None` です。公開名の全一覧は [pyxdw/__init__.py](pyxdw/__init__.py) にあります。

注釈を追加する通常の入口は、既存の `add_text_annotation()`、`add_sticky_note()`、
`add_rectangle()` です。`page_index` は0始まりで、`subtype` には観測済みXDW subtype codeを
指定します。次の例は1ページ目の付箋だけを削除します。

```python
from pyxdw import XdwReader, XdwWriter

reader = XdwReader(input_path)
writer = XdwWriter(reader)
writer.remove_annotations(0, subtype=0x1A)
writer.write(output_path, compact=False)
```

この例では先頭ページの付箋を削除し、ほかのページの注釈を維持します。先頭ページの
四角形も残ります。対応済み形式のオリジナルデータを保持して保存するには
`compact=False` を指定してください。添付付きの今回の編集結果を既定の
`compact=True` で保存すると `XdwUnsupportedFeatureError` になります。確認した範囲は
注釈削除で、WindowsのXDWAPI 9.0.11では添付2件の名前・順序・抽出内容が入力と一致しました。
`subtype` を省略すると、従来どおり指定ページの注釈をすべて削除します。
添付付き文書のその他の編集とcompact保存は未対応で、`XdwUnsupportedFeatureError` になります。

公開済みの `*_bytes` 補助関数は引き続き `pyxdw` から利用できます。名前は
`compact_document_bytes`、`delete_pages_bytes`、`extract_page_bytes`、
`merge_documents_bytes`、`remove_annotation_bytes`、`rotate_page_bytes`、
`select_pages_bytes`、`split_document_bytes`、`split_pages_bytes` です。
このうち `compact_document_bytes`、`extract_page_bytes`、`select_pages_bytes`、
`delete_pages_bytes`、`rotate_page_bytes`、`merge_documents_bytes` は、対応するCLIコマンドが
DocuWorksとの相互運用性を experimental と明示しています。この注意は他の `*_bytes` 関数に
自動的に当てはまるものではありません。

Writerの引数は編集前に検査します。型が違う場合は `TypeError`、ページ番号や注釈番号が範囲外の場合は
公開例外 `XdwIndexError` になります。`IndexError` と `ValueError` の両方を継承するため、どちらで捕捉しても
互換性を保ちます。`XdwError` の派生クラスではありません。

## 既知の制限

編集は検証済みのページ構成のみ対応し、注釈へのBMP外文字の書き込みには対応しません。
v9では `compact=True` でも履歴が残るため、過去の内容の除去には使えません。
画像抽出はページ描画ではなく、保存済みOCR文字列の読み取りはOCRの実行ではありません。
注釈回転や圧縮データの差異は [制限事項](docs/limitations.md) に記載しています。

上記サンプルには、JPEGの2ページ文書など、保護されていない検証済みの編集可能な入力が必要です。
カレントディレクトリへ画像と `output.xdw` を作成します。注釈座標の単位は0.01 mmです。

## テスト

```bash
python -m unittest discover -s tests
```

XDW のサンプルファイルは同梱していません。必要なテストは環境変数 `PYXDW_TESTDATA` が無ければスキップされます。公式 DocuWorks API による作成方法は [docs/validation.md](docs/validation.md) を参照してください。スキップ理由は外部フィクスチャの不足であり、DocuWorks本体がないためではありません。
データなしではコーデックやパーサーを検証し、文書編集の全体検証には外部フィクスチャが必要です。

## 謝辞

パブリックドメインの圧縮コード ar002 を通じて pyxdw の LZH コーデック開発に
貢献された奥村晴彦氏に、心より感謝申し上げます。

奥村氏は、[圧縮ソフトウェア開発の歴史についての記録](https://okumuralab.org/~okumura/compression/1990.html)の中で、
ソフトウェアの再配布や改変を歓迎し、次のように記しています。

> 無断転載無断改変等歓迎。

その貢献と、オープンなソフトウェア共有の精神に深く感謝します。

コードの由来についての詳細は [NOTICE](NOTICE) と
[第三者由来の情報](docs/third_party.md) を参照してください。

## ライセンス

[MIT License](LICENSE)。Copyright (c) 2026 Norimaki Code。

LZH コーデックの一部は、奥村晴彦氏がパブリックドメインとして公開した ar002 と構造が対応しており、その翻案である可能性があります。詳細は [NOTICE](NOTICE) と [docs/third_party.md](docs/third_party.md) を参照してください。
