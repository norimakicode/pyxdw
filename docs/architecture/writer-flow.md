# pyxdw Blueprint v1: Writer flow and state

## 状態表現

`XdwWriter` に enum や明示的 state machine はない。状態は次の2フィールドで表現される
（[`experimental.py:1258-1267`](../../pyxdw/experimental.py#L1258)）。

- `_reader: XdwReader | None`: 現在の source/candidate
- `_page_indices: list[int]`: Writer 上の論理ページ順。重複を許す

したがって Blueprint の状態遷移図は概念図であり、実装上の状態型ではない。

## 概念状態

| 状態 | 実装条件 | 許可される主な遷移 |
|---|---|---|
| 空 | `_reader is None`, `_page_indices == []` | clone/append/add/insert で source を受理 |
| 論理ページ列 | `_reader` があり、indices が source の自然順とは限らない | select/reverse/remove/同一 source の append |
| materialized candidate | 編集結果を表す新しい Reader を保持 | 続く編集、`to_bytes`, `write` |
| zero-page logical state | `_reader` があり、indices が空 | ページ追加は可能、`to_bytes` は拒否 |
| closed | `close()` 後。実装上は空と同じ | 再利用は可能だが、出力には再度 source が必要 |

`close()` は OS resource を閉じる処理ではない。ファイルハンドルを保持しておらず、
`_reader = None` と `_page_indices = []` にするだけである
（[`experimental.py:1285-1288`](../../pyxdw/experimental.py#L1285)）。context manager の exit もこれを呼ぶ
（[`experimental.py:1269-1273`](../../pyxdw/experimental.py#L1269)）。

## ページ編集

### 軽量な論理編集

同じ source 内の reorder/select/duplicate/remove は、可能な限り `_page_indices` の変更だけで表す。

- same-source `append`: indices を追加（[`experimental.py:1387-1428`](../../pyxdw/experimental.py#L1387)）
- same-source `insert_document`: slice insertion（[`experimental.py:1440-1470`](../../pyxdw/experimental.py#L1440)）
- `remove_page`, `select_pages`, `reverse_pages`: indices の操作
  （[`experimental.py:1538-1564`](../../pyxdw/experimental.py#L1538)）

### materialization

異なる source の追加・挿入は、現状態を `_materialized_reader` で自然な page order の XDW 候補へ変換し、
`merge_documents_bytes` で resource identifier と metadata 参照を再構築する
（[`experimental.py:1369-1377`](../../pyxdw/experimental.py#L1369)、
[`experimental.py:1411-1424`](../../pyxdw/experimental.py#L1411)、
[`experimental.py:1472-1483`](../../pyxdw/experimental.py#L1472)）。

回転・注釈・属性編集は byte builder を呼び、その戻り値を新しい `XdwReader` で開いてから `_reader` に採用する。
回転は [`experimental.py:1566-1583`](../../pyxdw/experimental.py#L1566)、annotation/metadata は
[`experimental.py:1275-1283`](../../pyxdw/experimental.py#L1275) と
[`experimental.py:1585-1644`](../../pyxdw/experimental.py#L1585) を参照する。

## 出力経路

`write(destination, compact=...)` → `to_bytes(compact=...)` → 必要なら page selection →
v9 判定 → v7/v10 なら compact rebuild、v9 なら append-only candidate 維持 → path/stream へ write、という経路である
（[`experimental.py:1646-1682`](../../pyxdw/experimental.py#L1646)）。

- page order が source の自然順なら `reader._data` をそのまま候補にする。
- order が異なる場合は `select_pages_bytes` が append-only generation を作る。
- `compact=True` でも v9 は compact しない。
- v7/v10 の compact は `compact_document_bytes` → `merge_documents_bytes` で current state のみを再構築する。
- path 出力は同じディレクトリ内の一時ファイルに完成済み bytes を書き、`os.replace` で公開する。既存の通常ファイルは成功時のみ置換し、symlink 出力は拒否する。
- stream の `write()` は従来どおり直接書き込み、短い byte count を返した場合は `OSError` にする。stream は原子的ではない。

## 再読込検証の正確な境界

「すべての出力が `write()` 直前に一律再検証される」という状態ではない。

- `_append_generation` は候補を `XdwReader` で再読込し、directory offsets と metadata を照合する
  （[`experimental.py:609-616`](../../pyxdw/experimental.py#L609)）。
- page selection、rotation、annotation、property、merge、compact、page extraction は、さらに対象固有の保存条件を照合する
  （例: [`experimental.py:181-238`](../../pyxdw/experimental.py#L181)、
  [`experimental.py:479-498`](../../pyxdw/experimental.py#L479)、
  [`experimental.py:1081-1129`](../../pyxdw/experimental.py#L1081)）。
- `to_bytes` は v9 判定のため Reader を構築するが、`write()` 自体は `to_bytes` の戻り値を独立に再検証しない
  （[`experimental.py:1662-1682`](../../pyxdw/experimental.py#L1662)）。
- 変更なし・自然順・`compact=False` は元の `reader._data` を返す。この経路では新しい候補生成がない。

## 編集失敗時の状態維持

多くの編集は、一時的な local `reader` / `candidate` を完成させてから `_reader` に代入するため、builder や再読込が
失敗した場合に stored state は変わらない。`rotate_page` のコメントにも「成功時のみ採用」と明記される
（[`experimental.py:1579-1583`](../../pyxdw/experimental.py#L1579)）。annotation と metadata も RHS の構築後に代入する。

ただし、「すべての失敗で内部状態が byte-for-byte 同一」とは確認できない。`add_page` / `insert_page` は page を先に追加または
cross-document merge した後、`page.rotate()` 由来の requested rotation を適用する。rotation が
`XdwUnsupportedFeatureError` なら追加 page を削除するが、cross-document case では materialized `_reader` 自体を元 source へ戻さない
（[`experimental.py:1306-1315`](../../pyxdw/experimental.py#L1306)、
[`experimental.py:1485-1536`](../../pyxdw/experimental.py#L1485)）。論理ページ集合は戻るが、内部 Reader/history の完全同一性は未確認である。
