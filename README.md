<p align="center">
  <img src="docs/banner.svg" alt="CarMedia Emulator от Kubiki Studio: водительский, пассажирский и HUD-дисплеи на Mac." width="100%">
</p>

<h1 align="center">CarMedia Emulator</h1>

<p align="center">Бесплатный macOS-лаунчер для разработки и тестирования приложений на совместимом образе Li Auto / Lixiang. Без аккаунта и оплаты.</p>

<p align="center">
  <a href="#сборка-и-тесты">Сборка</a> ·
  <a href="docs/build-android-image.md">Сборка образа Android</a> ·
  <a href="#запуск-с-образом">Запуск</a> ·
  <a href="CONTRIBUTING.md">Внести вклад</a> ·
  <a href="SECURITY.md">Безопасность</a> ·
  <a href="LICENSE">Apache-2.0</a>
</p>

| Driver | Passenger | HUD |
| :--- | :--- | :--- |
| `2880 × 1620` · Android user `0` | `2880 × 1620` · Copilot `21473` | `800 × 320` · проекция |

Каждый дисплей открывается в отдельном окне. Кадры и ввод идут через gRPC Android Emulator. Для локальных инструментов есть отдельный MCP-сервер: выключен по умолчанию, привязан к loopback и требует токен.

## Где взять образ

- **Запустить готовый r113:** [скачать ZIP с Я.Диска](https://disk.yandex.com/d/Asxm86J0Xc2azA) и пройти [установку](#запуск-с-образом). В этом образе есть оболочка Li Auto.
- **Собрать и доработать образ вручную:** [инструкция по сборке AAOS 11](docs/build-android-image.md) включает конфигурацию ARM64, исходники LiMesh и патчи VHAL и CarService. Открытый образ не включает оболочку Li Auto. Для сборок r114 и дальше на базе r113 нужно своё подготовленное дерево с совместимыми компонентами Li Auto. Готовый набор таких входов (патчи r44…r113, продуктовой слой, исходники framework, конфиг VHAL) лежит [отдельной папкой на Я.Диске](https://yadi.sk/d/LYZfOwVfSE-zvA) — состав, суммы и порядок распаковки описаны в [r113-source-reference.md](docs/r113-source-reference.md).

## Сборка и тесты

Нужен Mac с Apple Silicon и Xcode с **Swift 6.1 или новее**. Само приложение рассчитано на macOS 13+. Для тестов не нужны Android SDK, образ или аккаунт.

```bash
swift test --package-path apps/CarMediaEmulator
swift run --package-path apps/CarMediaEmulator CarMediaEmulator
```

Вторая команда открывает Debug-превью с имитацией готовой среды. Для локальной Release-сборки:

```bash
./scripts/build-macos-app.sh
open 'dist/CarMedia Emulator.app'
```

Скрипт собирает `.app` с локальной ad-hoc подписью. Он не устанавливает приложение и не формирует дистрибутив с образом.

## Запуск с образом

1. Установите **Android Emulator** и **Android SDK Platform-Tools** через [Android Studio SDK Manager](https://developer.android.com/studio/intro/update#sdk-manager).
2. Скачайте системный образ [r113.zip — Public AOSP OEM image](https://disk.yandex.com/d/Asxm86J0Xc2azA) (≈3,8 ГБ, внутри `arm64-v8a/system.img` + `vendor.img`, `ramdisk.img` и остальные файлы полного образа). SHA-256: `d092a542fd928b1ccb3ff7ab9d72c9661cb49136b6828a8dd4731019917f94b9`. Проверьте сумму после загрузки (`shasum -a 256 r113.zip`) и установите образ одной командой:
   ```
   scripts/install-image.sh путь/до/образа.zip
   ```
   Скрипт распакует архив в `system-images/android-30/android-automotive-lixiang/arm64-v8a/` внутри SDK и добавит шаблон `encryptionkey.img` (стандартный 18 МиБ образ из SDK; без него сборка гостя с шифрованием падает до загрузки). Можно и вручную — тогда `encryptionkey.img` положите рядом с `system.img` сами.
3. Откройте `.app`. По умолчанию используется `~/Library/Android/sdk`; существующая полная установка в `~/Library/Application Support/CarMedia Emulator/android-sdk` также поддерживается. Для нестандартного пути задайте `ANDROID_SDK_ROOT` при запуске. Приложение использует AVD `lixiang-a11` и serial `emulator-5554` — освободите этот serial, если он занят другим AVD.

## Внести вклад

Начать можно с документации, тестов или интерфейса — для них образ не нужен. Если хотите изменить формат запуска, дисплейный транспорт, транспорт MCP или поддержку Android-образов, сначала обсудите предложение в Issue. Порядок **fork → ветка → Pull Request → ревью** описан в [CONTRIBUTING.md](CONTRIBUTING.md).

CarMedia Emulator — независимый проект. Названия Li Auto и Lixiang обозначают совместимость и не означают, что производитель поддерживает проект.

## Лицензия

Код и документация проекта распространяются под [Apache License 2.0](LICENSE). Атрибуция сторонних компонентов — в [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
