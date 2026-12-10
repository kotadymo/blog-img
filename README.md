# blog-img

リポジトリ内の画像をWebP形式に変換するためのスクリプトです。

## 必要環境

- Python 3.10以上
- Pillow（`requirements.txt` に記載）

## セットアップ

リポジトリのルートで次を実行します。

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

PowerShellの実行ポリシーで有効化できない場合は、仮想環境を有効化せずに実行できます。

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe convert_to_webp.py --dry-run
```

## 実行方法

まず、ファイルを変更せず変換対象を確認します。

```powershell
python convert_to_webp.py --dry-run
```

リポジトリ全体のPNG、JPG、JPEGを、元ファイルと同じディレクトリにWebPとして出力します。
既に同名のWebPファイルがある場合は、既定ではスキップされます。

```powershell
python convert_to_webp.py
```

変換終了後、実際に変換できた画像について次の合計値が表示されます。

```text
元画像合計容量: 12.34 MB
変換後合計容量: 8.76 MB
削減率: 29.01%
```

特定のディレクトリだけを変換するには、先頭にディレクトリを指定します。

```powershell
python convert_to_webp.py .\itil5
```

変換後に元画像を削除する場合は、対象を確認してから次を実行します。

```powershell
python convert_to_webp.py --delete-originals
```

> `--delete-originals` は元ファイルを削除します。先に `--dry-run` で対象を確認してください。

## オプション

```text
usage: convert_to_webp.py [root] [options]
```

| オプション | 説明 | 既定値 |
| --- | --- | --- |
| `root` | 再帰的に検索するディレクトリ | スクリプトのあるディレクトリ |
| `--extensions` | カンマ区切りの入力拡張子 | `.png,.jpg,.jpeg` |
| `--quality` | WebP品質（0～100） | `85` |
| `--overwrite` | 既存のWebPファイルを上書き | 無効 |
| `--delete-originals` | 変換成功後に元画像を削除 | 無効 |
| `--dry-run` | 変換せず対象と出力先を表示 | 無効 |

たとえば品質90でPNGだけを変換し、既存のWebPを上書きするには次のように実行します。

```powershell
python convert_to_webp.py --extensions .png --quality 90 --overwrite
```

ヘルプは次のコマンドで表示できます。

```powershell
python convert_to_webp.py --help
```

```
python convert_to_webp.py --delete-originals --quality 80
```