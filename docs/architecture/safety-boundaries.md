# pyxdw Blueprint v1: safety boundaries

## 原則

pyxdw の拒否は、入力形式不正、resource 消費上限、未対応レイアウト、未検証機能、生成候補の自己検証失敗を区別する。
例外階層の正本は [`errors.py:4-64`](../../pyxdw/errors.py#L4)。

| 境界 | 代表例外 | 意味 |
|---|---|---|
| XDW ではない・構造不正 | `XdwNotXdwError`, `XdwFormatError` | header/TLV/metadata が構造条件を満たさない |
| 展開・画像上限 | `XdwLimitError` | 宣言値または実展開量が `XdwLimits` を超える |
| 未知の構造 | `XdwUnsupportedLayoutError` | XDW として読めるが page/resource layout を認識できない |
| 未検証機能 | `XdwUnsupportedFeatureError` | 安全に生成・解釈する根拠がない |
| 保護文書 | `XdwProtectedDocumentError` | 復号せず拒否する `XdwUnsupportedFeatureError` の派生 |
| 生成後の不整合 | `XdwVerificationError` | pyxdw 自身の read-back/round-trip 条件を満たさず候補を返さない |

## Reader 境界

- 14-byte tag `0x60` header と version field を要求する
  （[`reader.py:2420-2440`](../../pyxdw/reader.py#L2420)）。
- 最終 directory generation に page がない入力を拒否する
  （[`reader.py:2409-2418`](../../pyxdw/reader.py#L2409)）。
- 保護 envelope の内容は復号しない
  （[`reader.py:2266-2269`](../../pyxdw/reader.py#L2266)、
  [`errors.py:44-53`](../../pyxdw/errors.py#L44)）。
- TLV は definite length のみで、truncation、過大 length-of-length、境界越えを拒否する
  （[`tlv.py:28-74`](../../pyxdw/tlv.py#L28)）。
- 展開上限は `max_lzh_output`, `max_metadata`, `max_annotation_emf`, `max_image_bytes`,
  `max_image_dimension`, `max_total_decoded`
  （[`limits.py:11-35`](../../pyxdw/limits.py#L11)）。

## Writer 共通境界

- original-data trailer 付き文書の編集は未検証として拒否する
  （[`experimental.py:57-60`](../../pyxdw/experimental.py#L57)）。
- page selection は v7/v10 のみ。回転は v7/v9/v10 のうち検証済み page layout に限定する
  （[`experimental.py:181-196`](../../pyxdw/experimental.py#L181)、
  [`experimental.py:619-660`](../../pyxdw/experimental.py#L619)）。
- index の型・範囲、empty selection、duplicate 許可条件を `_validated_indices` が検査する
  （[`experimental.py:162-178`](../../pyxdw/experimental.py#L162)）。
- Writer は current directory generation の page だけを書ける。page object と source resource offsets の対応も確認する
  （[`experimental.py:1342-1362`](../../pyxdw/experimental.py#L1342)）。
- zero-page Writer は `to_bytes` できない
  （[`experimental.py:1654-1656`](../../pyxdw/experimental.py#L1654)）。

## 操作固有の拒否

- rotation: 角度は 90/180/270、page layout と v9 MRC 条件を満たす必要がある
  （[`experimental.py:639-660`](../../pyxdw/experimental.py#L639)）。
- transparent rectangle の resize は未検証として拒否する
  （[`experimental.py:439-475`](../../pyxdw/experimental.py#L439)）。
- text annotation は単一行・対応 EMF・対応文字範囲など annotation module の前提を満たす必要がある。
  詳細は [`annotation_text.py`](../../pyxdw/annotation_text.py) と
  [`docs/supported_features.md`](../supported_features.md#L20) を正本とする。
- merge/compact は observed v7/v10 metadata layout に限定し、v9 compact を行わない
  （[`experimental.py:816-879`](../../pyxdw/experimental.py#L816)、
  [`experimental.py:1097-1129`](../../pyxdw/experimental.py#L1097)、
  [`experimental.py:1662-1666`](../../pyxdw/experimental.py#L1662)）。

## 生成候補の保全検査

`_validate_preserved_pages` は page count と core/auxiliary resource payload の対応を比較する
（[`experimental.py:479-498`](../../pyxdw/experimental.py#L479)）。
`_append_generation` は metadata の TLV 全消費を圧縮前に確認し、候補を Reader で再読込して directory offsets と
decoded metadata を比較する
（[`experimental.py:501-516`](../../pyxdw/experimental.py#L501)、
[`experimental.py:607-616`](../../pyxdw/experimental.py#L607)）。

この自己検証は DocuWorks Viewer で開けることの代替ではない。公式 API/Viewer 比較済みの範囲は
[`docs/supported_features.md`](../supported_features.md) と [`docs/validation.md`](../validation.md) に従う。

## 未変更バイト列の意味

- append-only 編集では `candidate = reader._data + update` で元入力全体を prefix として保持する
  （[`experimental.py:605-607`](../../pyxdw/experimental.py#L605)）。
- directory の未知 field は変更対象でなければ元の field bytes をコピーする
  （[`experimental.py:545-595`](../../pyxdw/experimental.py#L545)）。
- resource payload は page selection/rotation で既存 envelope を参照し、merge/compact でも payload 自体を再圧縮しない。
  merge は identifier envelope を再符号化する場合がある
  （[`experimental.py:93-102`](../../pyxdw/experimental.py#L93)、
  [`experimental.py:816-831`](../../pyxdw/experimental.py#L816)）。

したがって「すべての未変更 record が常に同じ offset で byte-for-byte 保持される」は広すぎる。
append-only path では元 prefix が保持され、compact/merge path では resource payload の同一性が検証される、という区別が必要である。
