# pyxdw Blueprint v1: verification record

## 対象と方法

- 対象: Blueprint v1 の設計記述と pyxdw の実装
- 実施日: 2026-10-21
- 方法: source import、public export、Reader/Writer 実装、byte builder、例外・limit 実装を静的に照合し、既存 unit test を実行

分類は次の意味で使う。

- **確認済み**: 主張を直接支える code path がある。
- **一部確認**: 条件付きで成立するか、図の表現より実装の保証範囲が狭い。
- **未確認・不一致**: 根拠が不足するか、実装と異なる。Blueprint はこの分類に合わせて修正した。

## 照合結果

| 項目 | 分類 | 結果 | 主な根拠 |
|---|---|---|---|
| `XdwReader` / `XdwWriter` 公開 API | **確認済み** | package export は `__all__`、Writer façade は `writer.py`、実装本体は `experimental.py` | [`__init__.py:53-97`](../../pyxdw/__init__.py#L53), [`writer.py:9-30`](../../pyxdw/writer.py#L9), [`experimental.py:1247-1682`](../../pyxdw/experimental.py#L1247) |
| Reader から binary 解析層への依存 | **確認済み** | Reader は errors/limits/emf/lzh/page_metadata/tiff/tlv に直接依存し、metadata/resource を経て page model を構築 | [`reader.py:20-34`](../../pyxdw/reader.py#L20), [`reader.py:2256-2418`](../../pyxdw/reader.py#L2256) |
| Writer の状態遷移 | **一部確認** | `_reader` と `_page_indices` による概念状態は確認。明示的 state machine や enum は存在しないため図を「概念状態」へ修正 | [`experimental.py:1258-1267`](../../pyxdw/experimental.py#L1258), [`experimental.py:1369-1564`](../../pyxdw/experimental.py#L1369) |
| page 編集から XDW 出力まで | **確認済み** | logical indices → 必要時 materialize/merge → byte builder → `to_bytes` → path は一時ファイルから置換、stream は直接 write | [`experimental.py:1369-1536`](../../pyxdw/experimental.py#L1369), [`experimental.py:1646-1682`](../../pyxdw/experimental.py#L1646), [`output.py`](../../pyxdw/output.py) |
| 未対応形式・不正操作の拒否 | **確認済み** | format/layout/feature/limit/protection/verification を別例外で拒否し、version/layout/index/zero-page 条件がコード化される | [`errors.py:4-64`](../../pyxdw/errors.py#L4), [`experimental.py:57-60`](../../pyxdw/experimental.py#L57), [`experimental.py:162-196`](../../pyxdw/experimental.py#L162), [`experimental.py:619-660`](../../pyxdw/experimental.py#L619) |
| 編集失敗時の状態維持 | **一部確認** | rotate/annotation/metadata/cross-doc merge は成功後に stored state へ代入する。一方、requested rotation 付き cross-document add/insert の失敗は page を除くが materialized Reader の完全復元はしない | [`experimental.py:1306-1315`](../../pyxdw/experimental.py#L1306), [`experimental.py:1485-1536`](../../pyxdw/experimental.py#L1485), [`experimental.py:1579-1643`](../../pyxdw/experimental.py#L1579) |
| 出力時の再読込検証 | **一部確認** | 各主要 builder は candidate を Reader で再読込し固有条件を照合するが、`write()` 自体に独立した最終再検証はない | [`experimental.py:609-616`](../../pyxdw/experimental.py#L609), [`experimental.py:1081-1129`](../../pyxdw/experimental.py#L1081), [`experimental.py:1668-1682`](../../pyxdw/experimental.py#L1668) |
| 未変更 byte の保持 | **一部確認** | append-only path は元 bytes 全体を prefix 保持。merge/compact は container を再構築するが resource payload 同一性を検証。全 record/offset の同一性ではない | [`experimental.py:545-607`](../../pyxdw/experimental.py#L545), [`experimental.py:816-831`](../../pyxdw/experimental.py#L816), [`experimental.py:1097-1129`](../../pyxdw/experimental.py#L1097) |
| `close()` の動作 | **確認済み** | 外部 handle は保持せず、内部 Reader と page indices を空にするだけ。context exit からも呼ばれる | [`experimental.py:1269-1288`](../../pyxdw/experimental.py#L1269) |

## 修正した Blueprint の表現

1. 「すべての候補を出力直前に再読込」ではなく、「主要 byte builder が候補を再読込し、`write()` 自体は追加検証しない」とした。
2. Writer の図を実装 state machine ではなく概念状態として明記した。
3. materialization 後の page order が常に自然順であるという表現を削除した。
4. 編集失敗時の状態維持を無条件の保証から原則・条件付きへ変更した。
5. 未変更 byte の保持を append-only prefix と merge/compact の payload 保持に分けた。
6. `close()` が file close ではなく内部参照の解放であることを明記した。

### 修正前の不一致

| 修正前の主張 | 分類 | 修正理由 |
|---|---|---|
| `write()` の直前に候補全体を一律に再読込する | **未確認・不一致** | 再読込は主要 byte builder 内にある。`write()` は `to_bytes()` の戻り値を書くだけ |
| 編集が失敗すれば常に内部状態が完全に元へ戻る | **未確認・不一致** | requested rotation 付き cross-document add/insert は追加 page を除くが、materialized Reader の完全復元をしない |
| 未変更部分は全経路でファイル上の bytes/offset を保持する | **未確認・不一致** | append-only は元 prefix を保持する一方、merge/compact は container と identifier envelope を再構築する |

## 未確認事項

- requested rotation 付き cross-document `add_page` / `insert_page` が失敗した後、出力の意味的同一性は
  page removal から推測できるが、元 `_reader` / history と byte-for-byte 同一に戻る保証はない。
- static audit はすべての例外注入点を実行したものではない。既存 test が対象にする失敗経路以外は、今後専用 test がない限り
  「全操作で transactional」と表現しない。
- self read-back は XDWAPI/Viewer interoperability の証明ではない。検証済み feature の範囲は既存 validation 文書を正本とする。

## 実行結果

変更前後の `python3 -m unittest discover -s tests` はともに 81 tests 成功、10 skipped。
この Blueprint v1 整備では source と tests を変更していない。
