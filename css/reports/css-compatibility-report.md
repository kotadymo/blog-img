# CSS・HTML適合性検証報告

生成日時: 2026-12-20 10:36 UTC

## 検証範囲

4シリーズの全記事、各シリーズ目次、確認できた補足教材・テンプレートを静的解析しました。HTMLはBlogger投稿断片としてlxmlで解析し、共通CSS正本と各リポジトリの同期コピーを比較しています。

共通CSS: `/workspace/blog-img/css/series-common.css` (SHA-256 `b1b04446cc1902cee56641a8febb3ae40c10231a5f0c8cf258fa6a5c597fab00`)

## 作業開始時のコミットSHA

| リポジトリ | SHA |
|---|---|
| babok-zine | `ab7e504ba2208744799b2f332701af3f13edc12c` |
| dmbok-zine | `c11b0870f5049c4694cf47a4150fd9f5c6b53763` |
| cissp-zine | `b491cf33421602c416ccbf31920b49b92d13e588` |
| togaf-zine | `794e131ab31e56e971de1e77b4b924bce0401f90` |

## シリーズ別静的検証結果

| シリーズ | 記事 | 目次 | 補足/テンプレート | PASS | WARNING | FAIL |
|---|---:|---:|---:|---:|---:|---:|
| BABOK | 70/70 | 1 | 1 | 72 | 0 | 0 |
| DMBOK | 70/70 | 1 | 0 | 71 | 0 | 0 |
| CISSP | 70/70 | 1 | 0 | 71 | 0 | 0 |
| TOGAF | 60/60 | 1 | 1 | 62 | 0 | 0 |

## 主な検査

- 連番・欠番・重複、HTML構造解析、重複ID、先頭管理コメント、対象ラッパー。
- 会話行の話者variant、avatar/bubble、画像alt、記事番号に対応するアイキャッチURL。
- table-scrollの表ラッパー、figure/TOGAF図解、details/summary、TOGAF quizクラス。
- 目次のdata-slugと記事ファイル名の対応、重複、内部アンカー、画像alt。
- 共通CSSクラス一覧と未使用セレクター。クラスは用途確認なしに削除しません。

## 修正内容と修正前後の比較

- 共通CSS: 4種の目次ルートへスコープし、記事画像/SVGの比率保持とテーマの明暗両方で読める記事リンク・見出し色を追加。4コピーを正本へ同期。
- DMBOK表: 163件を70記事でインラインoverflowラッパーから `.table-scroll` に変更。
- DMBOKアイコン: 404の2 URLを既存WebPへ置換し、757参照を76ファイルで修正。
- 内容保全: 270記事の本文、管理コメント、演習問題、その他の非表示属性を比較。許可した表示用ラッパーとDMBOKアイコンsrc以外に差分はありません。
- CSS SHA-256: 開始時の正本 `69d6610685e2ce12fb2f7c99b9e86356fd58d9a6fa230012591c7db1c1ba805e2`, 同期コピー `e3e2c1220d3cac2712a66d16a95266c63cad00825009e4f0d6259d0b9303e6e7` → 最終正本・コピー `b1b04446cc1902cee56641a8febb3ae40c10231a5f0c8cf258fa6a5c597fab00`。

## 画像URLの到達性

重複除外 `278` URL: PASS 278, FAIL 0

## 個別の問題

静的検査の重大エラーはありません。

## ブラウザー表示検証

Chromium `156.0.8078.79`、Playwright、公開ブログの `page-skin-1` / `template-skin-1` CSSスナップショット (blogger-theme-snapshot.css) とサイドバー模擬枠で `276` ページをレンダリングしました。対象は全記事270件、目次4件、補足教材・テンプレート2件です。各ページを8幅×ライト/ダークの両条件で検証し、合計 `4416` 件の表示ケースを記録しました。

| シリーズ | ケース数 | PASS | FAIL |
|---|---:|---:|---:|
| BABOK | 1152 | 1152 | 0 |
| DMBOK | 1136 | 1136 | 0 |
| CISSP | 1136 | 1136 | 0 |
| TOGAF | 992 | 992 | 0 |

全体: PASS `4416`, FAIL `0`。横はみ出し、画像ロード/比率、会話行とアバター位置、表スクロール、TOGAFフロー、detailsとキーボード操作、内部アンカー、CSS/JavaScriptエラー、コントラストを該当ページで確認しました。最小コントラストは `4.58:1` です。代表スクリーンショットは `screenshots/` に `58枚` 保存しました。

## 実Blogger環境と対象外シリーズ

公開ブログ `https://www.yosoaidol.com/` のトップページから `page-skin-1` / `template-skin-1` を読み取り、固定スナップショットとして検証器に適用しました。公開フィードは全158件のうち取得上限の150件を確認しましたが、BABOK・DMBOK・CISSP・TOGAFの記事は含まれず、対象記事の本番ページDOM上での実表示は `NOT_TESTED` です。ブラウザー実行環境にFirefox/WebKitがないため、クロスブラウザ検証はChromiumのみです。ITILv5・QC・PMBOKの公開リポジトリを読み取り専用で調査し、対象ラッパーと `.series-index` の利用がないことを確認しました。

`css/series-common.css` は対象4シリーズのルートクラスに限定されます。対象外ページでの適用確認はクラススコープとHTMLクラス照合で行い、対象外リポジトリは変更していません。

## 既存検証器・回帰テスト

- 共通CSS互換性ユニットテスト: `4/4` PASS。Python構文チェックもPASS。
- DMBOK: `validate_articles.py`、`validate_datasets.py`、`validate_rendering.py` PASS (既存スモーク140/140)。
- CISSP: `validate_coverage.py`、`validate_datasets.py`、`validate_revision3.py` PASS。歴史的な `validate_revision2.py` は141件でFAILします。Draft 2のステータスと旧画像件数を前提とする検証器で、現在のRev 3原稿との期待値不一致です。記事データは変更していません。
- TOGAF: `validate_planning.py`、`validate_articles.py --require-all` PASS。
- BABOKには既存の検証器がありません。

## 最終判定

静的解析276/276と模擬Blogger環境の全幅・両テーマ検証4416/4416に合格しました。DMBOKの表示崩れと404画像参照を修正し、270記事の内容保全を確認しました。実Blogger本番の対象記事画面とFirefox/WebKitは未検証です。
