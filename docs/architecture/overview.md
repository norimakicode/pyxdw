# pyxdw Blueprint v1: overview

この資料は、pyxdw 0.4.0 の内部構造を AI が開発・保守・引き継ぎに使える形で記録する。
0.5.0 で追加した機能（回転テキストの編集、CLI の inventory・extract など）は、この資料にまだ反映していない。
記述内容は 2026-10-21 時点の実装照合記録に基づく。
ここに書かれていない形式や操作がサポートされるとは解釈しないこと。

## 設計原則

- ライブラリは pure Python で、DocuWorks、XDWAPI、Windows API を実行時に呼ばない。
- Reader は検証済みの構造だけをモデル化し、未知の最終世代レイアウトは拒否する。
- Writer は公式 API と比較済みのレイアウトに限定し、未検証の操作を推測で生成しない。
- 元の resource payload と未知のディレクトリフィールドは、変換上必要な箇所以外を保持する。
- 生成候補の検証範囲は builder ごとに異なる。`write()` に独立した全体検証段階はない。

根拠: [`reader.py` 先頭](../../pyxdw/reader.py#L1)、[`experimental.py` 先頭](../../pyxdw/experimental.py#L1)、
[`docs/architecture.md`](../architecture.md#L17)。

## 層と責務

| 層 | 主なモジュール | 責務 |
|---|---|---|
| 公開 API | `pyxdw/__init__.py`, `pyxdw/writer.py` | 公開名の再エクスポート。`writer.py` は実装本体ではなく façade |
| 読み取りモデル | `reader.py` | 入力取得、XDW ヘッダー、世代ディレクトリ、resource、page、annotation、抽出 API |
| 編集・生成 | `experimental.py` | ページ選択・削除・結合・回転・注釈・属性・圧縮整理、`XdwWriter` の状態管理 |
| メタデータ | `page_metadata.py`, `metadata.py`, `properties.py` | ページブロック、resource 参照、回転、文書属性 |
| 注釈 | `annotation_text.py`, `annotation_templates.py` | 注釈 metadata と appearance EMF の検証済み変換・テンプレート |
| バイナリ | `tlv.py`, `lzh.py` | BER 風 TLV と LZH 圧縮・展開 |
| メディア読取 | `emf.py`, `tiff.py` | EMF 文字抽出、CCITT G3/G4 の TIFF 包装 |
| 境界 | `limits.py`, `errors.py` | 展開量・画像サイズ上限と例外分類 |
| CLI | `__main__.py` | 公開 Reader/Writer 操作をコマンドへ接続 |

直接の import 関係は [`reader.py:20-34`](../../pyxdw/reader.py#L20) と
[`experimental.py:30-44`](../../pyxdw/experimental.py#L30) を参照する。
`writer.py` が `experimental.py` の実装を再エクスポートすることは
[`writer.py:9-30`](../../pyxdw/writer.py#L9) に明示されている。

## 公開 API の境界

パッケージ直下から公開する名前の正本は [`pyxdw/__init__.py:53-97`](../../pyxdw/__init__.py#L53) の
`__all__` である。主要な入口は次のとおり。

- 読み取り: `XdwReader`, `XdwPage`, `XdwGeneration`, `XdwResource`, `XdwAnnotation`
- 書き込み: `XdwWriter` と byte-level helper 群
- 検査: `inspect_protection`, `inspect_protected_resources`
- 制限・例外: `XdwLimits`, `XdwError` 以下の例外階層

`XdwWriter` の public method は Python の命名規約上アンダースコアを持たない method であり、
constructor/context manager、`add_metadata`, `close`, `merge`, `pages`, `page_count`,
`clone_document_from_reader`, `append`, `insert_document`, `add_page`, `insert_page`,
`remove_page`, `select_pages`, `reverse_pages`, `rotate_page`, annotation 操作、`to_bytes`, `write`
からなる。実装は [`experimental.py:1247-1682`](../../pyxdw/experimental.py#L1247)。

`XdwReader` は構築時に入力全体を bytes として保持し、`generations`、`current_generation`、`pages`
を公開する。補助出力は `get_generation_bytes` / `write_generation`、`get_page_bytes` / `write_page`、
`get_compacted_bytes` / `write_compacted`、`extract_text` である
（[`reader.py:2248-2584`](../../pyxdw/reader.py#L2248)）。

## 依存方向

通常の読み取り経路は次の方向である。

`XdwReader` → `tlv` / `limits` / `lzh` / `page_metadata` → `XdwGeneration` → `XdwPage` →
必要時に `emf` / `tiff` / annotation resource の遅延デコード。

Writer は Reader モデルの上に構築される。

`XdwWriter` → `experimental.py` の byte builder → `page_metadata` / `metadata` /
`properties` / annotation modules / `lzh` / `tlv` → 検証用 `XdwReader`。

循環を避けるため、Reader のページ抽出・圧縮整理 convenience method は
`experimental.py` を method 内で遅延 import する
（[`reader.py:2532-2561`](../../pyxdw/reader.py#L2532)）。

## 関連資料

- [Reader flow](reader-flow.md)
- [Writer flow](writer-flow.md)
- [Safety boundaries](safety-boundaries.md)
- [Blueprint verification](verification.md)
