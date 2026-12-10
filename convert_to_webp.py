#!/usr/bin/env python3

from __future__ import annotations

import argparse
import sys
from pathlib import Path

try:
    from PIL import Image, ImageOps
except ImportError:
    print("Pillow が見つかりません。`python -m pip install Pillow` を実行してください。", file=sys.stderr)
    raise SystemExit(2)

DEFAULT_EXTENSIONS = (".png", ".jpg", ".jpeg")
IGNORED_DIRECTORIES = {".git", ".venv", "venv", "node_modules"}


def parse_extensions(value: str) -> tuple[str, ...]:
    extensions = []
    for item in value.split(","):
        extension = item.strip().lower()
        if not extension:
            continue
        if not extension.startswith("."):
            extension = f".{extension}"
        if extension == ".webp":
            raise argparse.ArgumentTypeError("入力形式に .webp は指定できません。")
        extensions.append(extension)
    if not extensions:
        raise argparse.ArgumentTypeError("画像拡張子を1つ以上指定してください。")
    return tuple(dict.fromkeys(extensions))


def parse_quality(value: str) -> int:
    quality = int(value)
    if not 0 <= quality <= 100:
        raise argparse.ArgumentTypeError("品質は 0 から 100 の範囲で指定してください。")
    return quality


def image_files(root: Path, extensions: tuple[str, ...]) -> list[Path]:
    return sorted(
        path
        for path in root.rglob("*")
        if path.is_file()
        and path.suffix.lower() in extensions
        and IGNORED_DIRECTORIES.isdisjoint(path.parts)
    )


def has_transparency(image: Image.Image) -> bool:
    return image.mode in {"RGBA", "LA"} or (
        image.mode == "P" and "transparency" in image.info
    )


def format_size(byte_count: int) -> str:
    size = float(byte_count)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size < 1024 or unit == "TB":
            return f"{size:.2f} {unit}"
        size /= 1024
    return f"{size:.2f} TB"


def convert_image(source: Path, quality: int, overwrite: bool, dry_run: bool) -> str:
    destination = source.with_suffix(".webp")
    if destination.exists() and not overwrite:
        return f"スキップ: {destination}（既に存在します）"
    if dry_run:
        return f"変換予定: {source} -> {destination}"

    with Image.open(source) as opened:
        image = ImageOps.exif_transpose(opened)
        target_mode = "RGBA" if has_transparency(image) else "RGB"
        converted = image.convert(target_mode)
        converted.save(
            destination,
            format="WEBP",
            quality=quality,
            method=6,
        )

    return f"変換完了: {source} -> {destination}"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="指定したディレクトリ内の画像を WebP に変換します。"
    )
    parser.add_argument(
        "root",
        nargs="?",
        type=Path,
        default=Path(__file__).resolve().parent,
        help="検索対象のディレクトリ（既定: このスクリプトと同じディレクトリ）",
    )
    parser.add_argument(
        "--extensions",
        type=parse_extensions,
        default=DEFAULT_EXTENSIONS,
        help="変換する拡張子をカンマ区切りで指定（既定: .png,.jpg,.jpeg）",
    )
    parser.add_argument(
        "--quality",
        type=parse_quality,
        default=85,
        help="WebP の品質（0-100、既定: 85）",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="既存の WebP ファイルを上書きする",
    )
    parser.add_argument(
        "--delete-originals",
        action="store_true",
        help="変換に成功した元画像を削除する",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="変換せず対象と出力先だけを表示する",
    )
    return parser


def main() -> int:
    args = build_parser().parse_args()
    root = args.root.resolve()
    if not root.is_dir():
        print(f"ディレクトリが見つかりません: {root}", file=sys.stderr)
        return 1

    files = image_files(root, args.extensions)
    if not files:
        print(f"変換対象が見つかりません: {root}")
        return 0

    converted_count = 0
    skipped_count = 0
    error_count = 0
    original_total_size = 0
    converted_total_size = 0

    for source in files:
        try:
            result = convert_image(source, args.quality, args.overwrite, args.dry_run)
            print(result)
            if result.startswith("変換完了:"):
                converted_count += 1
                original_total_size += source.stat().st_size
                converted_total_size += source.with_suffix(".webp").stat().st_size
                if args.delete_originals:
                    source.unlink()
            elif result.startswith("変換予定:"):
                converted_count += 1
                original_total_size += source.stat().st_size
            else:
                skipped_count += 1
        except Exception as error:
            print(f"変換失敗: {source}: {error}", file=sys.stderr)
            error_count += 1

    action = "処理予定" if args.dry_run else "変換"
    print(
        f"完了: {action} {converted_count} 件 / "
        f"スキップ {skipped_count} 件 / エラー {error_count} 件"
    )
    print(f"元画像合計容量: {format_size(original_total_size)}")
    if args.dry_run:
        print("変換後合計容量: 未変換")
    else:
        print(f"変換後合計容量: {format_size(converted_total_size)}")
        if original_total_size:
            reduction = (1 - converted_total_size / original_total_size) * 100
            print(f"削減率: {reduction:.2f}%")
    return 1 if error_count else 0


if __name__ == "__main__":
    raise SystemExit(main())
