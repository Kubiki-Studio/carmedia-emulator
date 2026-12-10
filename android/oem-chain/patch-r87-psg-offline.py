#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# PsgLauncher (com.lixiang.psglauncher 2.0.1, экран пассажира): лента без облака Li Auto.
#
# СИМПТОМ: на экране 1 во весь экран "Load failed. tap to retry" (StartUpTipView.showErrorTip).
# ПОЧЕМУ: лента только облачная (api-hmi.chehejia.com, JWT, httpdns). MainFragment.onCreateView зовёт
#   loadFeedData только если NETCONFIGENTITY.isLoadInit() || isDefaultDataActive(), иначе showErrorTip.
#   Даже с сетью loadFeedDataNew = zip(локальные каналы, версия, реклама, лента): три облачных запроса,
#   любой отказ -> lambda$loadFeedDataNew$4 -> mMutableLiveDataFail -> MainFragment$8 -> showErrorTip.
#   Штатного офлайна нет: кэш ChjFeedCacheDatabase не рисуется (CacheChannelInfoObserver нигде не
#   создаётся, updateCacheUi выходит на mCacheChannelList == null), @Mock ни на одном retrofit-методе,
#   assets/mock/*.json в старом формате (results/hasNext) и нигде не читаются.
# ПРАВКА (только classes2.dex + новые assets, остальные записи apk байт-в-байт):
#   1) StartUpTipView.showErrorTip(): вместо картинки ошибки зовёт hideStartUpTip().
#      (Затрагивает и ChannelDetailActivity: там тоже не будет "Load failed".)
#   2) MainFragment.onCreateView: условие isLoad всегда true (снят if-eqz после isLoadInit()).
#   3) AdultViewModel.loadFeedDataNew: в начале OfflineFeed.tryApplyIfNoNetwork(this, z);
#      нет сети с INTERNET и маршрутами -> облако не трогаем, сразу офлайн-лента.
#   4) AdultViewModel.lambda$loadFeedDataNew$4 (единый сток ошибок облака): OfflineFeed.tryApply(this, z),
#      сеть есть, но облако не ответило -> та же офлайн-лента (после таймаута 60 с).
#   5) Новый класс com.carmedia.psg.OfflineFeed (+2 внутренних): читает assets/carmedia_offline/feed.json
#      Gson-ом приложения в FeedStreamEntity, при пустых каналах строит их (updateChannelData, фон),
#      на главном потоке pageInfo.reset() -> handleFeedAllInfoSucceed -> lambda$loadFeedDataNew$3,
#      то есть штатный путь успеха. Приватное через reflection.
#   6) assets/carmedia_offline/: feed.json (16 карточек, cardType 0) и обложки c01..c16 в 4 пропорциях
#      (2-3, 3-4, 16-9, 920-660); url file:///android_asset/..., их берёт запасной Glide-запрос
#      CardImgView (первый, CacheGlideUrl, только http). Ленту можно менять, не трогая dex.
# ПРОВЕРЕНО на emulator-5554 (bind mount поверх /system/priv-app/PsgLauncher/PsgLauncher.apk): лента
#   на экране через 0.4 с после старта, "Load failed" нет, листается, процесс не падает.
# ИНТЕГРАЦИЯ: apk в образ идёт через android_app_import "PsgLauncher" (patch-r67), certificate
#   "platform", dex_preopt выключен: сборка сама переподпишет apk, поэтому подпись здесь не нужна.
import hashlib, os, shutil, subprocess, sys, zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("AOSP_ROOT", "."))
APK = ROOT / "device/carmedia/lixiang/apps/PsgLauncher.apk"
NEW_DEX = HERE / "psg-offline" / "classes2.dex"
ASSETS = HERE / "psg-offline" / "assets" / "carmedia_offline"
BACKUP = HERE / "psg-offline" / "PsgLauncher.apk.before-psg-offline"
ORIG_DEX_MD5 = "c6f6fb0a98470b125c5d38f248b4079e"   # classes2.dex из дампа машины
NEW_DEX_MD5 = "ba4677f26768b2c9a829751b64be17a8"
PREFIX = "assets/carmedia_offline/"


def md5(b):
    return hashlib.md5(b).hexdigest()


def die(msg):
    print("ОШИБКА: " + msg)
    sys.exit(1)


def main():
    if md5(NEW_DEX.read_bytes()) != NEW_DEX_MD5:
        die("psg-offline/classes2.dex не тот (md5)")
    with zipfile.ZipFile(APK) as z:
        cur = md5(z.read("classes2.dex"))
    if cur == NEW_DEX_MD5:
        print("уже пропатчен, ничего не делаю")
        return
    if cur != ORIG_DEX_MD5:
        die("в %s неизвестный classes2.dex (%s), не трогаю" % (APK, cur))
    if not BACKUP.exists():
        shutil.copy2(APK, BACKUP)
    tmp = APK.with_suffix(".unaligned")
    with zipfile.ZipFile(APK) as src, zipfile.ZipFile(tmp, "w") as dst:
        for info in src.infolist():
            if info.filename.startswith(PREFIX):
                continue
            ni = zipfile.ZipInfo(info.filename, date_time=info.date_time)
            ni.compress_type = info.compress_type
            ni.external_attr = info.external_attr
            data = NEW_DEX.read_bytes() if info.filename == "classes2.dex" else src.read(info.filename)
            dst.writestr(ni, data)
        for p in sorted(ASSETS.iterdir()):
            ni = zipfile.ZipInfo(PREFIX + p.name, date_time=(2026, 9, 10, 0, 0, 0))
            ni.compress_type = zipfile.ZIP_DEFLATED if p.suffix == ".json" else zipfile.ZIP_STORED
            ni.external_attr = 0o644 << 16
            dst.writestr(ni, p.read_bytes())
    za = ROOT / "out/host/linux-x86/bin/zipalign"
    za = str(za) if za.exists() else shutil.which("zipalign")
    if not za:
        die("нет zipalign")
    aligned = APK.with_suffix(".aligned")
    subprocess.check_call([za, "-f", "-p", "4", str(tmp), str(aligned)])
    subprocess.check_call([za, "-c", "-p", "4", str(aligned)])
    tmp.unlink()
    aligned.replace(APK)
    print("пропатчен: %s, заменён classes2.dex, добавлено %d assets" % (APK, len(list(ASSETS.iterdir()))))


if __name__ == "__main__":
    main()
