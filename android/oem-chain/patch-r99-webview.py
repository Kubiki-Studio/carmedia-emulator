#!/usr/bin/env python3
"""Круг 99: исправить конфликт resource package ID mindui и WebView.

mindui-res нужен приложениям головы с фиксированным package ID 0x02 и загружается
в системный AssetManager каждого процесса. WebView собран как dynamic package (ID
0x00), а AOSP AssetManager2 без проверки назначает первому dynamic package ID 0x02.
В итоге mindui и com.android.webview попадают в одну PackageGroup, имя группы
остаётся mindui, и WebViewDelegate.getPackageId() падает с Package not found.

Применение: python3 patch-r99-webview.py /build/aosp
"""

import sys
from pathlib import Path


ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/build/aosp")
ASSET_MANAGER = ROOT / "frameworks/base/libs/androidfw/AssetManager2.cpp"
MARK = "carmedia (круг 99): fixed package IDs"
OLD = """      if (package->IsDynamic()) {
        package_id = next_package_id++;
      } else {
"""
NEW = """      if (package->IsDynamic()) {
        // carmedia (круг 99): fixed package IDs (mindui is 0x02) may already occupy the
        // next dynamic slot. AOSP normally has no fixed package between android (0x01)
        // and the app (0x7f), but the Lixiang framework does. Never merge a dynamic
        // shared library such as com.android.webview into that fixed PackageGroup.
        while (next_package_id < static_cast<int>(package_ids_.size())
                && package_ids_[next_package_id] != 0xff) {
          next_package_id++;
        }
        CHECK_LT(next_package_id, static_cast<int>(package_ids_.size()));
        package_id = next_package_id++;
      } else {
"""


def fail(message):
    print("ОШИБКА: " + message)
    raise SystemExit(1)


def main():
    if not ASSET_MANAGER.is_file():
        fail("не найден " + str(ASSET_MANAGER))
    source = ASSET_MANAGER.read_text(encoding="utf-8")
    if MARK in source:
        print("AssetManager2.cpp: правка уже стоит, пропускаю")
        return
    count = source.count(OLD)
    if count != 1:
        fail(f"AssetManager2.cpp: блок dynamic package найден {count} раз, ожидался один")
    ASSET_MANAGER.write_text(source.replace(OLD, NEW, 1), encoding="utf-8")
    print("AssetManager2.cpp: dynamic resource packages пропускают занятые fixed ID")
    print("Проверка: CookieManager в com.kubiki.carmedia и отсутствие Package not found в logcat")


if __name__ == "__main__":
    main()
