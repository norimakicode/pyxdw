# pyxdw Blueprint v1: Reader flow

## 入力から公開モデルまで

1. `XdwReader.__init__` は path、binary stream、bytes-like を `_read_input` で bytes 化する。
   binary stream が bytes を返さない場合は `TypeError` になる
   （[`reader.py:185-193`](../../pyxdw/reader.py#L185)、
   [`reader.py:2256-2265`](../../pyxdw/reader.py#L2256)）。
2. `_ReaderData` に reader 固有の `_DecodeBudget` を付ける。page/resource/generation は同じ bytes を参照するため、
   遅延展開も同じ予算へ加算される
   （[`reader.py:39-44`](../../pyxdw/reader.py#L39)、[`limits.py:38-78`](../../pyxdw/limits.py#L38)）。
3. `_validate_header` が先頭の tag `0x60`、14-byte header、version field `0x82` を検査する。
   PDF/ZIP/XBD など既知の非 XDW signature は `XdwNotXdwError` になる
   （[`reader.py:2420-2440`](../../pyxdw/reader.py#L2420)）。
4. `inspect_protection` の結果が復号不能な保護 resource layout を示す場合、
   `XdwProtectedDocumentError` を送出する
   （[`reader.py:2266-2269`](../../pyxdw/reader.py#L2266)）。
5. `_find_directories` を使い、失敗時だけ legacy `0x65` directory 探索へフォールバックする
   （[`reader.py:2270-2277`](../../pyxdw/reader.py#L2270)）。
6. 各 directory の offsets から `XdwResource` を構築し、前世代との差分を
   `removed_resource_offsets` / `added_resource_offsets` として保持する
   （[`reader.py:2281-2309`](../../pyxdw/reader.py#L2281)）。
7. resource-only grouping を先に試し、annotation/OCR など補助 resource が必要な場合だけ metadata を展開して
   metadata-based grouping へ進む。この fallback も未知の最終世代レイアウトを無条件には受理しない
   （[`reader.py:2310-2358`](../../pyxdw/reader.py#L2310)）。
8. metadata から rotation と page block を解決して不変 dataclass の page へ付与する
   （[`reader.py:2370-2405`](../../pyxdw/reader.py#L2370)）。
9. 最後の generation を `current_generation` とし、その pages を公開する。最終世代が zero-page なら
   `XdwFormatError` で拒否する
   （[`reader.py:2409-2418`](../../pyxdw/reader.py#L2409)）。

## 遅延デコード

- resource envelope 自体は TLV offset を保持し、`raw_bytes` / `payload_bytes` は元入力から slice する
  （[`reader.py:208-292`](../../pyxdw/reader.py#L208)）。
- LZH 展開は `XdwResource.decoded_data` など、そのデータが要求された時点で行う
  （[`reader.py:348-382`](../../pyxdw/reader.py#L348)）。
- `_DecodeBudget` は stream 単位上限と reader 全体上限を適用し、超過時は `XdwLimitError` を送出する
  （[`limits.py:45-78`](../../pyxdw/limits.py#L45)）。
- `cached_property` の結果は同じ object で再展開されないが、この上限は Python 全体のメモリ上限ではない
  （[`limits.py:12-20`](../../pyxdw/limits.py#L12)）。

## 世代とバイト保持

`generations` は append-only directory の履歴で、`get_generation_bytes` は選択世代の directory 終端までの
元入力 prefix をそのまま返す。したがって、この API に限れば byte-for-byte の履歴復元がコードから確認できる
（[`reader.py:2248-2253`](../../pyxdw/reader.py#L2248)、
[`reader.py:2515-2530`](../../pyxdw/reader.py#L2515)）。

一方、page 抽出や compact 出力は新しい container を再構築するため、ファイル全体の byte identity を意味しない。
それらは resource payload と意味上の page 構成を検証する
（[`experimental.py:1097-1129`](../../pyxdw/experimental.py#L1097)、
[`experimental.py:1152-1170`](../../pyxdw/experimental.py#L1152)）。

## Reader が公開する主な読み取り結果

- document metadata: `metadata`, `typed_metadata`, `original_data`
- page data: size、rotation、resource layout、annotation、画像、EMF/OCR text
- history: `generations`, `current_generation`, generation bytes
- safety observability: `limits`, `decoded_bytes`, `file_size`, `is_encrypted`

公開 package 名は [`__init__.py:53-97`](../../pyxdw/__init__.py#L53)、Reader の property/method は
[`reader.py:2442-2584`](../../pyxdw/reader.py#L2442) を正本とする。
