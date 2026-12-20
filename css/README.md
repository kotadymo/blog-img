# 共通CSSの運用と適合性検証

対象：BABOK・DMBOK・CISSP・TOGAF。ITIL・QC検定・PMBOKは対象外。

1. Bloggerのテーマをバックアップする。
2. テーマの追加CSSにある対象4シリーズ専用の旧ルールだけを削除する。他シリーズやテーマ本体は残す。
3. series-common.css の全文を追加CSSに1回だけ貼り付け、保存する。
4. 各シリーズの会話、表、解答、図をPCとスマートフォンで確認する。

正本はこのディレクトリの `series-common.css` です。各シリーズの `blog/css/blogger-dialogue.css` は同期コピーであり、自動同期ではありません。正本を変更したら、まず差分を確認し、明示的に `--write` を指定して4リポジトリへ同期します。

## 検証ツール

`scripts/series-config.json` にシリーズごとの記事数、ラッパークラス、目次ファイルを登録します。ローカルリポジトリを指定して静的検証を実行します。

```sh
python css/scripts/validate_css_compatibility.py \
  --repo babok=/path/to/babok-zine \
  --repo dmbok=/path/to/dmbok-zine \
  --repo cissp=/path/to/cissp-zine \
  --repo togaf=/path/to/togaf-zine
```

シリーズを限定する場合は `--series babok,togaf` を指定します。レポート出力先は `--out-dir` で変更できます。検査に失敗があれば終了コード1を返します。警告と未実施項目は結果CSVおよびMarkdown報告書に分けて記録します。

同期状態だけを確認するコマンドは次のとおりです。ファイルを書き換えるのは `--write` を付けた場合だけです。

```sh
python css/scripts/sync_common_css.py --repo babok=/path/to/babok-zine --repo dmbok=/path/to/dmbok-zine --repo cissp=/path/to/cissp-zine --repo togaf=/path/to/togaf-zine
python css/scripts/sync_common_css.py --write --repo babok=/path/to/babok-zine --repo dmbok=/path/to/dmbok-zine --repo cissp=/path/to/cissp-zine --repo togaf=/path/to/togaf-zine
```

Playwrightによる画面検証は全記事270件・固定ページ4件を網羅し、補足HTML/テンプレートも別のpage_typeで記録します。各HTMLを320、375、390、600、601、768、1024、1440pxの8幅とライト・ダーク両方で検査し、1ページ・幅・テーマごとの結果をCSVへ出力します。画像はチェックアウト済みの `blog-img` から再現可能な形で読み込み、到達性は静的検証の `--check-urls` で重複URLをまとめて確認します。各シリーズの第001話、中間、最終話、模擬試験、表/図解、長い会話、目次についてスマートフォンとPCの代表スクリーンショットだけを保存します。

`tests/fixtures/blogger-theme-snapshot.css` は公開ブログから取得した日付付きテーマCSSです。テーマが更新されたらfixtureを差し替えるか、最新CSSを `--theme-css` で指定してください。Chromium以外のブラウザーを検査する場合は、利用可能なPlaywrightブラウザーを別途指定する検査環境を用意します。

```sh
python css/scripts/validate_rendering.py --repo babok=/path/to/babok-zine --repo dmbok=/path/to/dmbok-zine --repo cissp=/path/to/cissp-zine --repo togaf=/path/to/togaf-zine
```

Python依存は `scripts/requirements.txt` を参照してください。PlaywrightのChromiumは別途 `python -m playwright install chromium` で導入できます。表示結果には模擬Blogger外枠での検査か、実Bloggerページでの検査かを明記してください。スクリーンショットは代表例だけ保存します。

共通CSSは記事ラッパーと4種の目次ルートにスコープします。クラス一覧で定義のない名前が見つかっても、意味的・管理用の利用を含み得るため、自動削除や自動装飾の根拠にはしません。
