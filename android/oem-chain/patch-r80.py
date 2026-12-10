#!/usr/bin/env python3
# Круг 80. Настоящая разметка звука головы Lixiang вместо эмуляторной.
#
# СИМПТОМ. В образе стоит стандартная эмуляторная разметка звука
# (device/generic/car/emulator/audio/car_audio_configuration.xml): три зоны, в главной четыре группы
# с обычными контекстами AOSP. Каналов Lixiang там нет, и приложения получают номер группы -1:
#
#   java.lang.IllegalArgumentException: groupId(-1) is out of range is out of range of [0, 3] (too low)
#     at android.car.media.CarAudioManager.getGroupVolume(CarAudioManager.java:271)
#     at com.lixiang.carcenter.platform.manager.CarAudioManagerProxy.getGroupVolume(...:98)
#     at com.chehejia.car.vehiclehealth.display.hu.tts.VehicleTTSManagerImpl.registerAudioVolumeListener(...:339)
#
# (230 падений com.chehejia.car.vehiclehealth за три минуты до круга 74). Круг 74 поставил ЗАПЛАТКУ в
# CarAudioZone.getVolumeGroup: на номер вне диапазона отдаётся первая группа. Этот круг лечит причину.
#
# ЧТО ПРОСИТ ОБОЛОЧКА. VehicleTTSManagerImpl.registerAudioVolumeListener кладёт usage 0x68 = 104 и зовёт
# CarAudioManagerProxy.getVolumeGroupIdForUsage (vehiclehealth.apk, smali_classes2, строка 2399).
# В framework.jar машины 104 это AudioAttributes.USAGE_TTS_IMPORTANT_DRIVING. Разбор всех приложений
# головы (dexlib2, все константы перед вызовом getVolumeGroupIdForUsage) дал такие usage:
#   1 (медиа: MediaCenter, LiSystemUI, TaskMaster, xmode, SSLink, TuningMaster),
#   108 USAGE_MEDIA_FRONT и 109 USAGE_MEDIA_REAR (LiSystemUI, MediaCenter, SSLink),
#   104 USAGE_TTS_IMPORTANT_DRIVING (vehiclehealth, ChjEid TtsRepo), 21 USAGE_KARAOKE (LassServer),
#   2 звонок (ChjBTPhone), 3, 11, 12 навигация (ChjOneMap), 0, и 20 USAGE_EID (TaskMaster).
#
# КАК ЭТО УСТРОЕНО НА МАШИНЕ (дамп HU_SS2MAXF, оба снимка совпадают побайтно):
# 1. /vendor/etc/car_audio_configuration.xml, версия 1, три зоны:
#    "primary zone": девять групп, по порядку
#      0 BUS00_MEDIA music | 1 BUS01_SYS_NOTIFICATION notification,alarm,system_sound + BUS06_RING
#      call_ring | 2 BUS02_NAV_GUIDANCE navigation | 3 BUS03_PHONE call | 4 BUS05_ASSISTANT voice_command
#      | 5 BUS07_NOA play_noa | 6 BUS00_MEDIA media_front | 7 BUS16_REAR_SEAT media_rear | 8 BUS11_Bmk bmk
#    "front passenger zone": одна группа, BUS08_FRONT_PASSENGER, все контексты;
#    "ai glasses zone": одна группа, BUS00_MEDIA, все контексты.
# 2. Контексты play_noa, media_front, media_rear, bmk это добавки Lixiang. Их CarService.apk
#    (smali_classes3/com/android/car/audio/CarAudioContext.smali) нумерует так:
#      INVALID 0, MUSIC 1, NAVIGATION 2, VOICE_COMMAND 3, CALL_RING 4, CALL 5, ALARM 6, NOTIFICATION 7,
#      SYSTEM_SOUND 8, NOA_SOUND 9, EMERGENCY 10, SAFETY 11, VEHICLE_STATUS 12, ANNOUNCEMENT 13,
#      MEDIA_FRONT 14, MEDIA_REAR 15, KARAOKE 16
#    и связывает с usage (массивы array_1..array_8 там же):
#      MUSIC {0,14,1}; NAVIGATION {12}; VOICE_COMMAND {11,16,102}; CALL_RING {6,105}; CALL {2,3};
#      ALARM {4}; NOTIFICATION {5,7,8,9,10}; SYSTEM_SOUND {13}; NOA_SOUND {103,104};
#      EMERGENCY {1000}; SAFETY {1001}; VEHICLE_STATUS {1002}; ANNOUNCEMENT {1003};
#      MEDIA_FRONT {108,1,0,14}; MEDIA_REAR {109,1,0,14}; KARAOKE {21}; INVALID {15},
#    после чего usage 1, 0 и 14 принудительно возвращаются в MUSIC.
#    Имена в XML (CarAudioZonesHelper.smali, clinit): play_noa 9, media_front 14, media_rear 15, bmk 16.
#    LEGACY_CONTEXTS машины {1..9, 14, 15, 16}: для версии 1 на группу с music автоматически
#    садятся только EMERGENCY, SAFETY, VEHICLE_STATUS, ANNOUNCEMENT.
# 3. Один адрес в двух группах (BUS00_MEDIA в 0 и 6) и в двух зонах (главная и ai glasses) машина
#    допускает: CarAudioZone.validateVolumeGroups пишет Log.w "Address appears in two groups" и помечает
#    группу, CarAudioZonesValidator.validateEachAddressAppearsAtMostOnce только Log.w.
#    AOSP в обоих местах отказывается грузить разметку.
#
# ПОЧЕМУ НЕЛЬЗЯ ПРОСТО ПОЛОЖИТЬ ФАЙЛ. В нашем CarAudioZonesHelper неизвестное имя контекста становится
# INVALID, и CarVolumeGroup.bind/CarAudioZone.validateVolumeGroups роняют CarService. Кроме того,
# нативный AudioPolicyMixCollection::registerMix (frameworks/av/.../AudioPolicyMix.cpp:85) на второй
# микс для того же адреса отвечает BAD_VALUE "registerMix(): mix already registered", а
# CarAudioService.setupDynamicRoutingLocked на этом бросает RuntimeException "registerAudioPolicy failed".
#
# ЧТО ДЕЛАЕТ ПРАВКА.
#  a) кладёт в device/carmedia/lixiang/etc/audio/ файл машины car_audio_configuration.xml без изменений
#     (sha256 сверяется) и нашу audio_policy_configuration.xml: эмуляторная политика с шинами машины
#     (те же адреса, имена, усиления; формат 16 бит 48 кГц, который пишет драйвер эмулятора);
#  b) в device/generic/car/emulator/audio/car_emulator_audio.mk подменяет источник этих двух файлов.
#     Не порядком PRODUCT_COPY_FILES в нашем .mk: там молча побеждает первая запись, а после
#     inherit-product ею оказывается эмуляторная, и сборка тихо увезла бы старую разметку;
#  c) CarAudioContext: нумерация и usage как у машины (выше), включая возврат 0, 1, 14 в MUSIC;
#  d) CarAudioZonesHelper: имена play_noa, media_front, media_rear, bmk и LEGACY_CONTEXTS машины;
#  e) CarAudioZone.validateVolumeGroups и CarAudioZonesValidator: повтор адреса предупреждение, как на
#     машине, а не отказ;
#  f) CarAudioDynamicRouting: один микс на адрес. Внутри зоны правила всех групп с этим адресом
#     сливаются (BUS00_MEDIA получает music и media_front), в следующих зонах уже занятый адрес микса
#     не получает (зона ai glasses маршрутов не даёт, у машины для неё своя логика
#     changeAiGlassesRoutingMix, которой у нас нет);
#  g) FocusInteraction: матрица фокуса AOSP 13x13 разворачивается до 17x17. У машины матрица 24x24 и
#     индексируется не контекстами (LiAudioFocusType), переносить её нельзя. Новые контексты берут
#     строку и столбец ближайшего контекста AOSP: NOA_SOUND как VEHICLE_STATUS, MEDIA_FRONT,
#     MEDIA_REAR и KARAOKE как MUSIC. Без этого запрос фокуса с контекстом 14..16 падал бы на
#     Preconditions.checkArgumentInRange в evaluateRequest.
#
# ИТОГ: usage 104 -> NOA_SOUND -> группа 5 главной зоны (BUS07_NOA), номер находится честно.
#
# ЗАПЛАТКА КРУГА 74 НЕ ТРОГАЕТСЯ. Её можно убрать отдельным кругом после проверки сборкой. На машине
# CarAudioZone.getVolumeGroup тоже бросает исключение на номере вне диапазона (smali там же), так что
# после снятия заплатки поведение совпадёт с машиной, в том числе для usage 20 (USAGE_EID из
# TaskMaster), которого нет ни в одном контексте и на машине.
#
# ПЕРЕД ПРИМЕНЕНИЕМ проверяется, что стоит правка круга 47b (AudioAttributes принимает usage Lixiang):
# без неё buildAttributesWithUsage(102..109) бросил бы IllegalArgumentException прямо при старте
# CarAudioService. Разметка проверяется без сборки (адреса, подключённые устройства, маршруты, усиления,
# шаг внутри группы, полнота контекстов в каждой зоне, номера групп для usage оболочки).
#
# РАЗМЕР ОБРАЗА: два XML в /vendor/etc, меньше 20 КБ.

import hashlib
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/build/aosp")
AUDIO_SRC = ROOT / "packages/services/Car/service/src/com/android/car/audio"
CONTEXT = AUDIO_SRC / "CarAudioContext.java"
HELPER = AUDIO_SRC / "CarAudioZonesHelper.java"
ZONE = AUDIO_SRC / "CarAudioZone.java"
VALIDATOR = AUDIO_SRC / "CarAudioZonesValidator.java"
ROUTING = AUDIO_SRC / "CarAudioDynamicRouting.java"
FOCUS = AUDIO_SRC / "FocusInteraction.java"
ATTRS = ROOT / "frameworks/base/media/java/android/media/AudioAttributes.java"
EMU_MK = ROOT / "device/generic/car/emulator/audio/car_emulator_audio.mk"
OUT_DIR = ROOT / "device/carmedia/lixiang/etc/audio"
CAR_XML = OUT_DIR / "car_audio_configuration.xml"
POLICY_XML = OUT_DIR / "audio_policy_configuration.xml"

MARK = "круг 80"
CAR_XML_SHA256 = "39d1e1db04f37fcc17a6fbea5c619c13229e5f103a56456e4d91715f2f295217"

CAR_XML_TEXT = r'''<?xml version="1.0" encoding="utf-8"?>
<!--
/*
 * Copyright (c) 2019, The Linux Foundation. All rights reserved.
 * Not a Contribution.
 */
-->
<!-- Copyright (C) 2018 The Android Open Source Project

     Licensed under the Apache License, Version 2.0 (the "License");
     you may not use this file except in compliance with the License.
     You may obtain a copy of the License at

          http://www.apache.org/licenses/LICENSE-2.0

     Unless required by applicable law or agreed to in writing, software
     distributed under the License is distributed on an "AS IS" BASIS,
     WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
     See the License for the specific language governing permissions and
     limitations under the License.
-->

<!--
  Defines the audio configuration in a car, including
    - Audio zones
    - Display to audio zone mappings
    - Context to audio bus mappings
    - Volume groups
  in the car environment.
-->
<carAudioConfiguration version="1">
    <zones>
        <zone name="primary zone" isPrimary="true">
            <volumeGroups>
                <group>
                    <device address="BUS00_MEDIA">
                        <context context="music"/>
                    </device>
                </group>
                <group>
                    <device address="BUS01_SYS_NOTIFICATION">
                        <context context="notification"/>
                        <context context="alarm"/>
                        <context context="system_sound"/>
                    </device>
                    <device address="BUS06_RING">
                        <context context="call_ring"/>
                    </device>
                </group>
                <group>
                    <device address="BUS02_NAV_GUIDANCE">
                        <context context="navigation"/>
                    </device>
                </group>
                <group>
                    <device address="BUS03_PHONE">
                        <context context="call"/>
                    </device>
                </group>
                <group>
                    <device address="BUS05_ASSISTANT">
                        <context context="voice_command"/>
                    </device>
                </group>
                <group>
                    <device address="BUS07_NOA">
                        <context context="play_noa"/>
                    </device>
                </group>
                <group>
                    <device address="BUS00_MEDIA">
                        <context context="media_front"/>
                    </device>
                </group>
                <group>
                    <device address="BUS16_REAR_SEAT">
                        <context context="media_rear"/>
                    </device>
                </group>
                <group>
                    <device address="BUS11_Bmk">
                        <context context="bmk"/>
                    </device>
                </group>
            </volumeGroups>
            <displays>
                <display port="0"/>
            </displays>
            <!-- to specify displays associated with this audio zone, use the following tags
                <displays>
                    <display port="1"/>
                    <display port="2"/>
                </displays>
                where port is the physical port of the display (See DisplayAddress.Phyisical)
            -->
        </zone>
        <zone name="front passenger zone">
            <volumeGroups>
                <group>
                    <device address="BUS08_FRONT_PASSENGER">
                        <context context="music"/>
                        <context context="navigation"/>
                        <context context="alarm"/>
                        <context context="voice_command"/>
                        <context context="call"/>
                        <context context="call_ring"/>
                        <context context="notification"/>
                        <context context="system_sound"/>
                        <context context="play_noa"/>
                        <context context="media_front"/>
                        <context context="media_rear"/>
                        <context context="bmk"/>
                    </device>
                </group>
            </volumeGroups>
            <displays>
                <display port="1"/>
            </displays>
        </zone>
        <zone name="ai glasses zone">
            <volumeGroups>
                <group>
                    <device address="BUS00_MEDIA">
                        <context context="music"/>
                        <context context="navigation"/>
                        <context context="alarm"/>
                        <context context="voice_command"/>
                        <context context="call"/>
                        <context context="call_ring"/>
                        <context context="notification"/>
                        <context context="system_sound"/>
                        <context context="play_noa"/>
                        <context context="media_front"/>
                        <context context="media_rear"/>
                        <context context="bmk"/>
                    </device>
                </group>
            </volumeGroups>
        </zone>
    </zones>
</carAudioConfiguration>
'''

POLICY_XML_TEXT = r'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<!-- Copyright (C) 2018 The Android Open Source Project

     Licensed under the Apache License, Version 2.0 (the "License");
     you may not use this file except in compliance with the License.
     You may obtain a copy of the License at

          http://www.apache.org/licenses/LICENSE-2.0

     Unless required by applicable law or agreed to in writing, software
     distributed under the License is distributed on an "AS IS" BASIS,
     WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
     See the License for the specific language governing permissions and
     limitations under the License.
-->
<!--
  carmedia (круг 80): политика звука эмулятора с шинами головы Lixiang (HU_SS2MAXF).

  Основа: device/generic/car/emulator/audio/audio_policy_configuration.xml (HAL audio.primary.caremu
  его и понимает). Выходные шины заменены на шины машины из её
  /vendor/etc/audio_policy_configuration.xml: те же адреса (BUS00_MEDIA ... BUS16_REAR_SEAT),
  те же имена tagName и mixPort, те же усиления (от -7200 до 0 mB, по умолчанию -3600,
  шаг 72 у медиа, переднего пассажира и задних мест, шаг 360 у остальных). Адреса обязаны совпадать
  с car_audio_configuration.xml машины, иначе CarAudioZonesHelper бросает
  "Output device address ... does not belong to any configured output device".

  Отличия от машины, сознательно:
  - формат везде PCM 16 бит 48000 Гц стерео: драйвер эмулятора пишет только так, а у машины медиа
    32 бита и Bmk 16000 Гц;
  - флаг AUDIO_OUTPUT_FLAG_PRIMARY на каждом выходе, как в эмуляторной политике (так проверено на этом
    HAL), у машины он только у media;
  - входы (микрофоны, тюнер, тоновые шины) оставлены эмуляторные: у машины свои шины BUS04/09/17_INPUT,
    но car_audio_configuration.xml версии 1 входов не описывает;
  - служебные выходы QTI (deep_buffer, compressed_offload, voip и прочие) и динамик/гарнитуры не нужны.
-->
<audioPolicyConfiguration version="1.0" xmlns:xi="http://www.w3.org/2001/XInclude">
    <globalConfiguration speaker_drc_enabled="true"/>

    <modules>
        <!-- Primary Audio HAL -->
        <module name="primary" halVersion="3.0">
            <attachedDevices>
                <item>Media Bus</item>
                <item>Sys Notification Bus</item>
                <item>Nav Guidance Bus</item>
                <item>Phone Bus</item>
                <item>Noa Bus</item>
                <item>Assistant Bus</item>
                <item>Ring Bus</item>
                <item>Front Passenger Bus</item>
                <item>Rear Seat Bus</item>
                <item>Bmk Bus</item>
                <item>Built-In Mic</item>
                <item>Built-In Back Mic</item>
                <item>Echo-Reference Mic</item>
                <item>FM Tuner</item>
                <item>Tone Generator 0</item>
                <item>Tone Generator 1</item>
            </attachedDevices>
            <defaultOutputDevice>Media Bus</defaultOutputDevice>
            <mixPorts>
                <mixPort name="media" role="source"
                        flags="AUDIO_OUTPUT_FLAG_PRIMARY">
                    <profile name="" format="AUDIO_FORMAT_PCM_16_BIT"
                             samplingRates="48000"
                             channelMasks="AUDIO_CHANNEL_OUT_STEREO"/>
                </mixPort>
                <mixPort name="sys_notification" role="source"
                        flags="AUDIO_OUTPUT_FLAG_PRIMARY">
                    <profile name="" format="AUDIO_FORMAT_PCM_16_BIT"
                             samplingRates="48000"
                             channelMasks="AUDIO_CHANNEL_OUT_STEREO"/>
                </mixPort>
                <mixPort name="nav_guidance" role="source"
                        flags="AUDIO_OUTPUT_FLAG_PRIMARY">
                    <profile name="" format="AUDIO_FORMAT_PCM_16_BIT"
                             samplingRates="48000"
                             channelMasks="AUDIO_CHANNEL_OUT_STEREO"/>
                </mixPort>
                <mixPort name="noa" role="source"
                        flags="AUDIO_OUTPUT_FLAG_PRIMARY">
                    <profile name="" format="AUDIO_FORMAT_PCM_16_BIT"
                             samplingRates="48000"
                             channelMasks="AUDIO_CHANNEL_OUT_STEREO"/>
                </mixPort>
                <mixPort name="phone" role="source"
                        flags="AUDIO_OUTPUT_FLAG_PRIMARY">
                    <profile name="" format="AUDIO_FORMAT_PCM_16_BIT"
                             samplingRates="48000"
                             channelMasks="AUDIO_CHANNEL_OUT_STEREO"/>
                </mixPort>
                <mixPort name="Karaoke" role="source"
                        flags="AUDIO_OUTPUT_FLAG_PRIMARY">
                    <profile name="" format="AUDIO_FORMAT_PCM_16_BIT"
                             samplingRates="48000"
                             channelMasks="AUDIO_CHANNEL_OUT_STEREO"/>
                </mixPort>
                <mixPort name="assistant" role="source"
                        flags="AUDIO_OUTPUT_FLAG_PRIMARY">
                    <profile name="" format="AUDIO_FORMAT_PCM_16_BIT"
                             samplingRates="48000"
                             channelMasks="AUDIO_CHANNEL_OUT_STEREO"/>
                </mixPort>
                <mixPort name="ring" role="source"
                        flags="AUDIO_OUTPUT_FLAG_PRIMARY">
                    <profile name="" format="AUDIO_FORMAT_PCM_16_BIT"
                             samplingRates="48000"
                             channelMasks="AUDIO_CHANNEL_OUT_STEREO"/>
                </mixPort>
                <mixPort name="front_passenger" role="source"
                        flags="AUDIO_OUTPUT_FLAG_PRIMARY">
                    <profile name="" format="AUDIO_FORMAT_PCM_16_BIT"
                             samplingRates="48000"
                             channelMasks="AUDIO_CHANNEL_OUT_STEREO"/>
                </mixPort>
                <mixPort name="rear_seat" role="source"
                        flags="AUDIO_OUTPUT_FLAG_PRIMARY">
                    <profile name="" format="AUDIO_FORMAT_PCM_16_BIT"
                             samplingRates="48000"
                             channelMasks="AUDIO_CHANNEL_OUT_STEREO"/>
                </mixPort>
                <mixPort name="primary input" role="sink">
                    <profile name="" format="AUDIO_FORMAT_PCM_16_BIT"
                             samplingRates="8000,11025,12000,16000,22050,24000,32000,44100,48000"
                             channelMasks="AUDIO_CHANNEL_IN_MONO,AUDIO_CHANNEL_IN_STEREO,AUDIO_CHANNEL_IN_FRONT_BACK"/>
                </mixPort>
                <mixPort name="mixport_tuner0" role="sink">
                    <profile name="" format="AUDIO_FORMAT_PCM_16_BIT"
                             samplingRates="48000"
                             channelMasks="AUDIO_CHANNEL_IN_STEREO"/>
                </mixPort>
                <mixPort name="mixport_input_bus_tone_zone_0" role="sink">
                    <profile name="" format="AUDIO_FORMAT_PCM_16_BIT"
                             samplingRates="48000"
                             channelMasks="AUDIO_CHANNEL_IN_STEREO"/>
                </mixPort>
                <mixPort name="mixport_input_bus_tone_zone_1" role="sink">
                    <profile name="" format="AUDIO_FORMAT_PCM_16_BIT"
                             samplingRates="48000"
                             channelMasks="AUDIO_CHANNEL_IN_STEREO"/>
                </mixPort>
            </mixPorts>
            <devicePorts>
                <devicePort tagName="Media Bus" role="sink" type="AUDIO_DEVICE_OUT_BUS"
                        address="BUS00_MEDIA">
                    <profile name="" format="AUDIO_FORMAT_PCM_16_BIT"
                            samplingRates="48000" channelMasks="AUDIO_CHANNEL_OUT_STEREO"/>
                    <gains>
                        <gain name="" mode="AUDIO_GAIN_MODE_JOINT"
                                minValueMB="-7200" maxValueMB="0" defaultValueMB="-3600" stepValueMB="72"/>
                    </gains>
                </devicePort>
                <devicePort tagName="Sys Notification Bus" role="sink" type="AUDIO_DEVICE_OUT_BUS"
                        address="BUS01_SYS_NOTIFICATION">
                    <profile name="" format="AUDIO_FORMAT_PCM_16_BIT"
                            samplingRates="48000" channelMasks="AUDIO_CHANNEL_OUT_STEREO"/>
                    <gains>
                        <gain name="" mode="AUDIO_GAIN_MODE_JOINT"
                                minValueMB="-7200" maxValueMB="0" defaultValueMB="-3600" stepValueMB="360"/>
                    </gains>
                </devicePort>
                <devicePort tagName="Nav Guidance Bus" role="sink" type="AUDIO_DEVICE_OUT_BUS"
                        address="BUS02_NAV_GUIDANCE">
                    <profile name="" format="AUDIO_FORMAT_PCM_16_BIT"
                            samplingRates="48000" channelMasks="AUDIO_CHANNEL_OUT_STEREO"/>
                    <gains>
                        <gain name="" mode="AUDIO_GAIN_MODE_JOINT"
                                minValueMB="-7200" maxValueMB="0" defaultValueMB="-3600" stepValueMB="360"/>
                    </gains>
                </devicePort>
                <devicePort tagName="Phone Bus" role="sink" type="AUDIO_DEVICE_OUT_BUS"
                        address="BUS03_PHONE">
                    <profile name="" format="AUDIO_FORMAT_PCM_16_BIT"
                            samplingRates="48000" channelMasks="AUDIO_CHANNEL_OUT_STEREO"/>
                    <gains>
                        <gain name="" mode="AUDIO_GAIN_MODE_JOINT"
                                minValueMB="-7200" maxValueMB="0" defaultValueMB="-3600" stepValueMB="360"/>
                    </gains>
                </devicePort>
                <devicePort tagName="Assistant Bus" role="sink" type="AUDIO_DEVICE_OUT_BUS"
                        address="BUS05_ASSISTANT">
                    <profile name="" format="AUDIO_FORMAT_PCM_16_BIT"
                            samplingRates="48000" channelMasks="AUDIO_CHANNEL_OUT_STEREO"/>
                    <gains>
                        <gain name="" mode="AUDIO_GAIN_MODE_JOINT"
                                minValueMB="-7200" maxValueMB="0" defaultValueMB="-3600" stepValueMB="360"/>
                    </gains>
                </devicePort>
                <devicePort tagName="Ring Bus" role="sink" type="AUDIO_DEVICE_OUT_BUS"
                        address="BUS06_RING">
                    <profile name="" format="AUDIO_FORMAT_PCM_16_BIT"
                            samplingRates="48000" channelMasks="AUDIO_CHANNEL_OUT_STEREO"/>
                    <gains>
                        <gain name="" mode="AUDIO_GAIN_MODE_JOINT"
                                minValueMB="-7200" maxValueMB="0" defaultValueMB="-3600" stepValueMB="360"/>
                    </gains>
                </devicePort>
                <devicePort tagName="Noa Bus" role="sink" type="AUDIO_DEVICE_OUT_BUS"
                        address="BUS07_NOA">
                    <profile name="" format="AUDIO_FORMAT_PCM_16_BIT"
                            samplingRates="48000" channelMasks="AUDIO_CHANNEL_OUT_STEREO"/>
                    <gains>
                        <gain name="" mode="AUDIO_GAIN_MODE_JOINT"
                                minValueMB="-7200" maxValueMB="0" defaultValueMB="-3600" stepValueMB="360"/>
                    </gains>
                </devicePort>
                <devicePort tagName="Front Passenger Bus" role="sink" type="AUDIO_DEVICE_OUT_BUS"
                        address="BUS08_FRONT_PASSENGER">
                    <profile name="" format="AUDIO_FORMAT_PCM_16_BIT"
                            samplingRates="48000" channelMasks="AUDIO_CHANNEL_OUT_STEREO"/>
                    <gains>
                        <gain name="" mode="AUDIO_GAIN_MODE_JOINT"
                                minValueMB="-7200" maxValueMB="0" defaultValueMB="-3600" stepValueMB="72"/>
                    </gains>
                </devicePort>
                <devicePort tagName="Bmk Bus" role="sink" type="AUDIO_DEVICE_OUT_BUS"
                        address="BUS11_Bmk">
                    <profile name="" format="AUDIO_FORMAT_PCM_16_BIT"
                            samplingRates="48000" channelMasks="AUDIO_CHANNEL_OUT_STEREO"/>
                    <gains>
                        <gain name="" mode="AUDIO_GAIN_MODE_JOINT"
                                minValueMB="-7200" maxValueMB="0" defaultValueMB="-3600" stepValueMB="360"/>
                    </gains>
                </devicePort>
                <devicePort tagName="Rear Seat Bus" role="sink" type="AUDIO_DEVICE_OUT_BUS"
                        address="BUS16_REAR_SEAT">
                    <profile name="" format="AUDIO_FORMAT_PCM_16_BIT"
                            samplingRates="48000" channelMasks="AUDIO_CHANNEL_OUT_STEREO"/>
                    <gains>
                        <gain name="" mode="AUDIO_GAIN_MODE_JOINT"
                                minValueMB="-7200" maxValueMB="0" defaultValueMB="-3600" stepValueMB="72"/>
                    </gains>
                </devicePort>
                <devicePort tagName="Built-In Mic" type="AUDIO_DEVICE_IN_BUILTIN_MIC" role="source">
                    <profile name="" format="AUDIO_FORMAT_PCM_16_BIT"
                            samplingRates="8000,11025,12000,16000,22050,24000,32000,44100,48000"
                            channelMasks="AUDIO_CHANNEL_IN_MONO,AUDIO_CHANNEL_IN_STEREO,AUDIO_CHANNEL_IN_FRONT_BACK"/>
                </devicePort>
                <devicePort tagName="Built-In Back Mic" type="AUDIO_DEVICE_IN_BACK_MIC" role="source">
                    <profile name="" format="AUDIO_FORMAT_PCM_16_BIT"
                            samplingRates="8000,11025,12000,16000,22050,24000,32000,44100,48000"
                            channelMasks="AUDIO_CHANNEL_IN_MONO,AUDIO_CHANNEL_IN_STEREO,AUDIO_CHANNEL_IN_FRONT_BACK"/>
                </devicePort>
                <devicePort tagName="Echo-Reference Mic" type="AUDIO_DEVICE_IN_ECHO_REFERENCE" role="source">
                    <profile name="" format="AUDIO_FORMAT_PCM_16_BIT"
                            samplingRates="8000,11025,12000,16000,22050,24000,32000,44100,48000"
                            channelMasks="AUDIO_CHANNEL_IN_MONO,AUDIO_CHANNEL_IN_STEREO,AUDIO_CHANNEL_IN_FRONT_BACK"/>
                </devicePort>
                <devicePort tagName="FM Tuner" type="AUDIO_DEVICE_IN_FM_TUNER" role="source"
                        address="tuner0">
                    <profile name="" format="AUDIO_FORMAT_PCM_16_BIT"
                            samplingRates="48000" channelMasks="AUDIO_CHANNEL_IN_STEREO"/>
                    <gains>
                        <gain name="" mode="AUDIO_GAIN_MODE_JOINT"
                                minValueMB="-3200" maxValueMB="600" defaultValueMB="0" stepValueMB="100"/>
                    </gains>
                </devicePort>
                <devicePort tagName="Tone Generator 0" type="AUDIO_DEVICE_IN_BUS" role="source"
                            address="input_bus_tone_zone_0">
                    <profile name="" format="AUDIO_FORMAT_PCM_16_BIT"
                             samplingRates="48000" channelMasks="AUDIO_CHANNEL_IN_STEREO"/>
                    <gains>
                        <gain name="" mode="AUDIO_GAIN_MODE_JOINT"
                              minValueMB="-3200" maxValueMB="600" defaultValueMB="0" stepValueMB="100"/>
                    </gains>
                </devicePort>
                <devicePort tagName="Tone Generator 1" type="AUDIO_DEVICE_IN_BUS" role="source"
                            address="input_bus_tone_zone_1">
                    <profile name="" format="AUDIO_FORMAT_PCM_16_BIT"
                             samplingRates="48000" channelMasks="AUDIO_CHANNEL_IN_STEREO"/>
                    <gains>
                        <gain name="" mode="AUDIO_GAIN_MODE_JOINT"
                              minValueMB="-3200" maxValueMB="600" defaultValueMB="0" stepValueMB="100"/>
                    </gains>
                </devicePort>
            </devicePorts>
            <!-- route declaration, i.e. list all available sources for a given sink -->
            <routes>
                <route type="mix" sink="Media Bus" sources="media"/>
                <route type="mix" sink="Sys Notification Bus" sources="sys_notification"/>
                <route type="mix" sink="Nav Guidance Bus" sources="nav_guidance"/>
                <route type="mix" sink="Phone Bus" sources="phone"/>
                <route type="mix" sink="Noa Bus" sources="noa"/>
                <route type="mix" sink="Assistant Bus" sources="assistant"/>
                <route type="mix" sink="Ring Bus" sources="ring"/>
                <route type="mix" sink="Bmk Bus" sources="Karaoke"/>
                <route type="mix" sink="Front Passenger Bus" sources="front_passenger"/>
                <route type="mix" sink="Rear Seat Bus" sources="rear_seat"/>
                <route type="mix" sink="primary input" sources="Built-In Mic,Built-In Back Mic,Echo-Reference Mic"/>
                <route type="mix" sink="mixport_tuner0" sources="FM Tuner"/>
                <route type="mix" sink="mixport_input_bus_tone_zone_0" sources="Tone Generator 0"/>
                <route type="mix" sink="mixport_input_bus_tone_zone_1" sources="Tone Generator 1"/>
            </routes>

        </module>

        <!-- A2dp Audio HAL -->
        <xi:include href="a2dp_audio_policy_configuration.xml"/>

        <!-- Usb Audio HAL -->
        <xi:include href="usb_audio_policy_configuration.xml"/>

        <!-- Remote Submix Audio HAL -->
        <xi:include href="r_submix_audio_policy_configuration.xml"/>

    </modules>
    <!-- End of Modules section -->

    <!-- Volume section -->

    <xi:include href="audio_policy_volumes.xml"/>
    <xi:include href="default_volume_tables.xml"/>

    <!-- End of Volume section -->

</audioPolicyConfiguration>
'''

# Контексты и usage машины (см. шапку). Используются только проверкой разметки.
CAR_CONTEXTS = {
    "music": 1, "navigation": 2, "voice_command": 3, "call_ring": 4, "call": 5, "alarm": 6,
    "notification": 7, "system_sound": 8, "play_noa": 9, "emergency": 10, "safety": 11,
    "vehicle_status": 12, "announcement": 13, "media_front": 14, "media_rear": 15, "bmk": 16,
}
CAR_LEGACY = [1, 2, 3, 4, 5, 6, 7, 8, 9, 14, 15, 16]
USAGE_TO_CONTEXT = {}
for _ctx, _usages in [(1, [0, 14, 1]), (2, [12]), (3, [11, 16, 102]), (4, [6, 105]), (5, [2, 3]),
                      (6, [4]), (7, [5, 7, 8, 9, 10]), (8, [13]), (9, [103, 104]), (10, [1000]),
                      (11, [1001]), (12, [1002]), (13, [1003]), (14, [108, 1, 0, 14]),
                      (15, [109, 1, 0, 14]), (16, [21]), (0, [15])]:
    for _u in _usages:
        USAGE_TO_CONTEXT[_u] = _ctx
for _u in (1, 0, 14):
    USAGE_TO_CONTEXT[_u] = 1
# usage, которые оболочка передаёт в getVolumeGroupIdForUsage константой, и ожидаемая группа главной зоны
EXPECTED_PRIMARY_GROUP = {104: 5, 1: 0, 0: 0, 108: 6, 109: 7, 21: 8, 2: 3, 3: 3, 11: 4, 12: 2}


def fail(msg):
    print("ОШИБКА: " + msg)
    raise SystemExit(1)


def read(p):
    if not p.is_file():
        fail("не найден " + str(p))
    return p.read_text(encoding="utf-8")


def replace_once(src, old, new, what):
    n = src.count(old)
    if n != 1:
        fail(what + ": якорь найден " + str(n) + " раз, ожидался ровно один")
    return src.replace(old, new, 1)


# ---------------------------------------------------------------- проверка разметки без сборки

def check_layout(car_text, policy_text):
    car = ET.fromstring(car_text.encode("utf-8"))
    pol = ET.fromstring(policy_text.encode("utf-8"))
    module = None
    for m in pol.iter("module"):
        if m.get("name") == "primary":
            module = m
    if module is None:
        fail("политика: нет модуля primary")
    ports = {}
    for dp in module.iter("devicePort"):
        ports[dp.get("tagName")] = dp
    bus_by_addr = {}
    for tag, dp in ports.items():
        if dp.get("type") == "AUDIO_DEVICE_OUT_BUS" and dp.get("role") == "sink":
            bus_by_addr[dp.get("address")] = dp
    attached = {i.text.strip() for i in module.iter("item")}
    mixports = {mp.get("name") for mp in module.iter("mixPort")}
    routed = {}
    for r in module.iter("route"):
        routed.setdefault(r.get("sink"), []).extend(s.strip() for s in r.get("sources").split(","))
    default = module.find("defaultOutputDevice")
    if default is None or default.text.strip() not in ports:
        fail("политика: defaultOutputDevice не указывает на существующее устройство")

    def step_of(addr):
        dp = bus_by_addr[addr]
        gains = [g for g in dp.iter("gain") if g.get("mode") == "AUDIO_GAIN_MODE_JOINT"]
        if not gains:
            fail("политика: у " + addr + " нет усиления AUDIO_GAIN_MODE_JOINT (CarAudioDeviceInfo его требует)")
        g = gains[0]
        mn, mx, df, st = (int(g.get(k)) for k in ("minValueMB", "maxValueMB", "defaultValueMB", "stepValueMB"))
        if (mx - mn) % st or (df - mn) % st or not (mn <= df <= mx):
            fail("политика: усиление " + addr + " не согласовано с шагом")
        return st

    if car.get("version") != "1":
        fail("разметка: ожидалась версия 1, как у машины")
    non_legacy = [c for c in sorted(set(CAR_CONTEXTS.values())) if c not in CAR_LEGACY]
    zones = list(car.iter("zone"))
    primary_groups = None
    for zone in zones:
        seen = set()
        groups = []
        for group in zone.iter("group"):
            steps = set()
            ctxs = []
            for dev in group.iter("device"):
                addr = dev.get("address")
                if addr not in bus_by_addr:
                    fail("разметка: адрес " + addr + " не объявлен в политике как AUDIO_DEVICE_OUT_BUS")
                tag = bus_by_addr[addr].get("tagName")
                if tag not in attached:
                    fail("политика: " + tag + " нет в attachedDevices, getDevices его не покажет")
                srcs = routed.get(tag, [])
                if not srcs or any(s not in mixports for s in srcs):
                    fail("политика: к " + tag + " нет маршрута от существующего mixPort")
                steps.add(step_of(addr))
                for c in dev.iter("context"):
                    name = c.get("context").lower()
                    if name not in CAR_CONTEXTS:
                        fail("разметка: неизвестный контекст " + name)
                    ctxs.append(CAR_CONTEXTS[name])
                    if CAR_CONTEXTS[name] == 1:
                        ctxs.extend(non_legacy)
            if len(steps) != 1:
                fail("разметка: в группе зоны '" + zone.get("name") + "' разный шаг усиления " + str(steps))
            for c in ctxs:
                if c in seen:
                    fail("разметка: контекст " + str(c) + " в двух группах зоны '" + zone.get("name") + "'")
                seen.add(c)
            groups.append(ctxs)
        if seen != set(CAR_CONTEXTS.values()):
            fail("разметка: в зоне '" + zone.get("name") + "' не все 16 контекстов: " + str(sorted(seen)))
        if zone.get("isPrimary") == "true":
            primary_groups = groups
        print("  зона '%s': групп %d, контекстов %d" % (zone.get("name"), len(groups), len(seen)))
    if primary_groups is None:
        fail("разметка: нет главной зоны")
    for usage, want in sorted(EXPECTED_PRIMARY_GROUP.items()):
        ctx = USAGE_TO_CONTEXT.get(usage, 0)
        got = next((i for i, g in enumerate(primary_groups) if ctx in g), -1)
        print("  usage %4d -> контекст %2d -> группа %d" % (usage, ctx, got))
        if got != want:
            fail("разметка: usage " + str(usage) + " попал в группу " + str(got) + ", ожидалась " + str(want))
    ctx20 = USAGE_TO_CONTEXT.get(20, 0)
    print("  usage   20 (USAGE_EID) -> контекст %d, группы нет и на машине" % ctx20)


# ---------------------------------------------------------------- правки исходников

CTX_CONST_OLD = """    /*
     * Emergency related sounds such as collision warnings
     */
    static final int EMERGENCY = 9;
    /*
     * Safety sounds such as obstacle detection when backing up or when changing lanes
     */
    static final int SAFETY = 10;
    /*
     * Vehicle Status related sounds such as check engine light or seat belt chimes
     */
    static final int VEHICLE_STATUS = 11;
    /*
     * Announcement such as traffic announcements
     */
    static final int ANNOUNCEMENT = 12;
"""

CTX_CONST_NEW = """    // carmedia (круг 80): нумерация и состав контекстов как в CarService.apk головы Lixiang
    // (com.android.car.audio.CarAudioContext машины): NOA_SOUND встаёт девятым, EMERGENCY..ANNOUNCEMENT
    // сдвигаются на единицу, в конце MEDIA_FRONT, MEDIA_REAR, KARAOKE. Номера внутренние: наружу
    // (CarAudioManager, HAL AudioControl V2) уходят usage и номера групп, а не контексты.
    /*
     * Lixiang: подсказки при движении (USAGE_TTS_DRIVING 103, USAGE_TTS_IMPORTANT_DRIVING 104),
     * в разметке машины контекст play_noa, шина BUS07_NOA
     */
    static final int NOA_SOUND = 9;
    /*
     * Emergency related sounds such as collision warnings
     */
    static final int EMERGENCY = 10;
    /*
     * Safety sounds such as obstacle detection when backing up or when changing lanes
     */
    static final int SAFETY = 11;
    /*
     * Vehicle Status related sounds such as check engine light or seat belt chimes
     */
    static final int VEHICLE_STATUS = 12;
    /*
     * Announcement such as traffic announcements
     */
    static final int ANNOUNCEMENT = 13;
    /*
     * Lixiang: медиа передних мест (USAGE_MEDIA_FRONT 108), контекст media_front
     */
    static final int MEDIA_FRONT = 14;
    /*
     * Lixiang: медиа задних мест (USAGE_MEDIA_REAR 109), контекст media_rear, шина BUS16_REAR_SEAT
     */
    static final int MEDIA_REAR = 15;
    /*
     * Lixiang: караоке (USAGE_KARAOKE 21), контекст bmk, шина BUS11_Bmk
     */
    static final int KARAOKE = 16;
"""

CTX_ARRAY_OLD = """            SYSTEM_SOUND,
            EMERGENCY,
            SAFETY,
            VEHICLE_STATUS,
            ANNOUNCEMENT
    };

    private static final SparseArray<String> CONTEXT_NAMES"""

CTX_ARRAY_NEW = """            SYSTEM_SOUND,
            NOA_SOUND,
            EMERGENCY,
            SAFETY,
            VEHICLE_STATUS,
            ANNOUNCEMENT,
            MEDIA_FRONT,
            MEDIA_REAR,
            KARAOKE
    };

    private static final SparseArray<String> CONTEXT_NAMES"""

CTX_NAMES_OLD = """        CONTEXT_NAMES.append(SYSTEM_SOUND, "SYSTEM_SOUND");
        CONTEXT_NAMES.append(EMERGENCY, "EMERGENCY");
        CONTEXT_NAMES.append(SAFETY, "SAFETY");
        CONTEXT_NAMES.append(VEHICLE_STATUS, "VEHICLE_STATUS");
        CONTEXT_NAMES.append(ANNOUNCEMENT, "ANNOUNCEMENT");
"""

CTX_NAMES_NEW = """        CONTEXT_NAMES.append(SYSTEM_SOUND, "SYSTEM_SOUND");
        CONTEXT_NAMES.append(NOA_SOUND, "NOA_SOUND");
        CONTEXT_NAMES.append(EMERGENCY, "EMERGENCY");
        CONTEXT_NAMES.append(SAFETY, "SAFETY");
        CONTEXT_NAMES.append(VEHICLE_STATUS, "VEHICLE_STATUS");
        CONTEXT_NAMES.append(ANNOUNCEMENT, "ANNOUNCEMENT");
        CONTEXT_NAMES.append(MEDIA_FRONT, "MEDIA_FRONT");
        CONTEXT_NAMES.append(MEDIA_REAR, "MEDIA_REAR");
        CONTEXT_NAMES.append(KARAOKE, "KARAOKE");
"""

CTX_VOICE_OLD = """        CONTEXT_TO_USAGES.put(VOICE_COMMAND,
                new int[]{
                        AudioAttributes.USAGE_ASSISTANCE_ACCESSIBILITY,
                        AudioAttributes.USAGE_ASSISTANT
                });

        CONTEXT_TO_USAGES.put(CALL_RING,
                new int[]{
                        AudioAttributes.USAGE_NOTIFICATION_RINGTONE
                });
"""

CTX_VOICE_NEW = """        CONTEXT_TO_USAGES.put(VOICE_COMMAND,
                new int[]{
                        AudioAttributes.USAGE_ASSISTANCE_ACCESSIBILITY,
                        AudioAttributes.USAGE_ASSISTANT,
                        102 // carmedia (круг 80): Lixiang USAGE_TTS
                });

        CONTEXT_TO_USAGES.put(CALL_RING,
                new int[]{
                        AudioAttributes.USAGE_NOTIFICATION_RINGTONE,
                        105 // carmedia (круг 80): Lixiang USAGE_TTS_INCOMING_CALL
                });
"""

CTX_SYS_OLD = """        CONTEXT_TO_USAGES.put(SYSTEM_SOUND,
                new int[]{
                        AudioAttributes.USAGE_ASSISTANCE_SONIFICATION
                });
"""

CTX_SYS_NEW = """        CONTEXT_TO_USAGES.put(SYSTEM_SOUND,
                new int[]{
                        AudioAttributes.USAGE_ASSISTANCE_SONIFICATION
                });

        // carmedia (круг 80): usage Lixiang, значения из android.media.AudioAttributes машины
        CONTEXT_TO_USAGES.put(NOA_SOUND,
                new int[]{
                        103, // USAGE_TTS_DRIVING
                        104  // USAGE_TTS_IMPORTANT_DRIVING (vehiclehealth, ChjEid)
                });
"""

CTX_ANN_OLD = """        CONTEXT_TO_USAGES.put(ANNOUNCEMENT,
                new int[]{
                        AudioAttributes.USAGE_ANNOUNCEMENT
                });
"""

CTX_ANN_NEW = """        CONTEXT_TO_USAGES.put(ANNOUNCEMENT,
                new int[]{
                        AudioAttributes.USAGE_ANNOUNCEMENT
                });

        // carmedia (круг 80): как на машине, медиа передних и задних мест включает и обычные медиа
        // usage, но в USAGE_TO_CONTEXT они ниже возвращаются в MUSIC
        CONTEXT_TO_USAGES.put(MEDIA_FRONT,
                new int[]{
                        108, // USAGE_MEDIA_FRONT
                        AudioAttributes.USAGE_MEDIA,
                        AudioAttributes.USAGE_UNKNOWN,
                        AudioAttributes.USAGE_GAME
                });

        CONTEXT_TO_USAGES.put(MEDIA_REAR,
                new int[]{
                        109, // USAGE_MEDIA_REAR
                        AudioAttributes.USAGE_MEDIA,
                        AudioAttributes.USAGE_UNKNOWN,
                        AudioAttributes.USAGE_GAME
                });

        CONTEXT_TO_USAGES.put(KARAOKE,
                new int[]{
                        21 // USAGE_KARAOKE (LassServer KaraokeManagerMaster)
                });
"""

CTX_LOOP_OLD = """            for (@AttributeUsage int usage : usages) {
                USAGE_TO_CONTEXT.put(usage, audioContext);
            }
        }
    }
"""

CTX_LOOP_NEW = """            for (@AttributeUsage int usage : usages) {
                USAGE_TO_CONTEXT.put(usage, audioContext);
            }
        }
        // carmedia (круг 80): как на машине. Иначе последняя запись (MEDIA_REAR) забрала бы
        // USAGE_MEDIA, и вся музыка вместе с DEFAULT_AUDIO_CONTEXT уехала бы в группу задних мест.
        USAGE_TO_CONTEXT.put(AudioAttributes.USAGE_MEDIA, MUSIC);
        USAGE_TO_CONTEXT.put(AudioAttributes.USAGE_UNKNOWN, MUSIC);
        USAGE_TO_CONTEXT.put(AudioAttributes.USAGE_GAME, MUSIC);
    }
"""

CTX_INTDEF_OLD = """            SYSTEM_SOUND,
            EMERGENCY,
            SAFETY,
            VEHICLE_STATUS,
            ANNOUNCEMENT
    })"""

CTX_INTDEF_NEW = """            SYSTEM_SOUND,
            NOA_SOUND,
            EMERGENCY,
            SAFETY,
            VEHICLE_STATUS,
            ANNOUNCEMENT,
            MEDIA_FRONT,
            MEDIA_REAR,
            KARAOKE
    })"""

HELPER_MAP_OLD = """        CONTEXT_NAME_MAP.put("announcement", CarAudioContext.ANNOUNCEMENT);
"""

HELPER_MAP_NEW = """        CONTEXT_NAME_MAP.put("announcement", CarAudioContext.ANNOUNCEMENT);
        // carmedia (круг 80): имена контекстов Lixiang из CarAudioZonesHelper машины
        CONTEXT_NAME_MAP.put("play_noa", CarAudioContext.NOA_SOUND);
        CONTEXT_NAME_MAP.put("media_front", CarAudioContext.MEDIA_FRONT);
        CONTEXT_NAME_MAP.put("media_rear", CarAudioContext.MEDIA_REAR);
        CONTEXT_NAME_MAP.put("bmk", CarAudioContext.KARAOKE);
"""

HELPER_LEGACY_OLD = """            CarAudioContext.NOTIFICATION,
            CarAudioContext.SYSTEM_SOUND
    };"""

HELPER_LEGACY_NEW = """            CarAudioContext.NOTIFICATION,
            CarAudioContext.SYSTEM_SOUND,
            // carmedia (круг 80): как у машины, контексты Lixiang разрешены в разметке версии 1 и
            // не садятся автоматически на группу music. Массив обязан быть по возрастанию
            // (Arrays.binarySearch): 9, 14, 15, 16.
            CarAudioContext.NOA_SOUND,
            CarAudioContext.MEDIA_FRONT,
            CarAudioContext.MEDIA_REAR,
            CarAudioContext.KARAOKE
    };"""

ZONE_OLD = """            // One address should not appear in two groups
            for (String address : group.getAddresses()) {
                if (!addresses.add(address)) {
                    Log.e(CarLog.TAG_AUDIO, "Address appears in two groups: " + address);
                    return false;
                }
            }"""

ZONE_NEW = """            // One address should not appear in two groups
            // carmedia (круг 80): у машины BUS00_MEDIA стоит в группах music и media_front, и её
            // CarAudioZone здесь только предупреждает. Делаем так же.
            for (String address : group.getAddresses()) {
                if (!addresses.add(address)) {
                    Log.w(CarLog.TAG_AUDIO, "Address appears in two groups: " + address);
                }
            }"""

VALIDATOR_OLD = """                    if (!addresses.add(address)) {
                        throw new RuntimeException("Device with address "
                                + address + " appears in multiple volume groups or audio zones");
                    }"""

VALIDATOR_NEW = """                    if (!addresses.add(address)) {
                        // carmedia (круг 80): у машины BUS00_MEDIA в двух группах главной зоны и в
                        // зоне ai glasses, её валидатор здесь только предупреждает. Делаем так же;
                        // второй микс на тот же адрес не заводит CarAudioDynamicRouting.
                        android.util.Log.w("CAR.AUDIO", "Device with address "
                                + address + " appears in multiple volume groups or audio zones");
                    }"""

ROUTING_START = "    static void setupAudioDynamicRouting(AudioPolicy.Builder builder,"
ROUTING_END = "    private static AudioAttributes buildAttributesWithUsage("
ROUTING_MUST = "Note that one can not register audio mix for same bus more than once."

ROUTING_NEW = """    // carmedia (круг 80): один микс на адрес. Нативный AudioPolicyMixCollection::registerMix
    // отвечает BAD_VALUE на второй микс для того же адреса, и registerAudioPolicy падает целиком.
    // В разметке машины BUS00_MEDIA стоит в группах music и media_front главной зоны и ещё в зоне
    // ai glasses. Внутри зоны правила всех групп с одним адресом сливаются в один микс, в следующих
    // зонах уже занятый адрес микса не получает. Порядок миксов прежний: зоны по номеру, группы по
    // порядку, поэтому общие usage (медиа у media_rear) достаются первой группе, как и раньше.
    static void setupAudioDynamicRouting(AudioPolicy.Builder builder,
            SparseArray<CarAudioZone> carAudioZones) {
        java.util.Set<String> usedAddresses = new java.util.HashSet<>();
        for (int i = 0; i < carAudioZones.size(); i++) {
            CarAudioZone zone = carAudioZones.valueAt(i);
            java.util.Map<String, CarAudioDeviceInfo> infos = new java.util.LinkedHashMap<>();
            java.util.Map<String, java.util.Set<Integer>> usagesByAddress =
                    new java.util.LinkedHashMap<>();
            for (CarVolumeGroup group : zone.getVolumeGroups()) {
                for (String address : group.getAddresses()) {
                    if (usedAddresses.contains(address)) {
                        Log.w(CarLog.TAG_AUDIO, "Address " + address + " of zone " + zone.getId()
                                + " already has a mix in an earlier zone, skipping");
                        continue;
                    }
                    infos.putIfAbsent(address, group.getCarAudioDeviceInfoForAddress(address));
                    java.util.Set<Integer> usages = usagesByAddress.computeIfAbsent(address,
                            k -> new java.util.LinkedHashSet<>());
                    for (int carAudioContext : group.getContextsForAddress(address)) {
                        for (int usage : CarAudioContext.getUsagesForContext(carAudioContext)) {
                            usages.add(usage);
                        }
                    }
                }
            }
            for (java.util.Map.Entry<String, java.util.Set<Integer>> e
                    : usagesByAddress.entrySet()) {
                String address = e.getKey();
                usedAddresses.add(address);
                if (e.getValue().isEmpty()) {
                    // It's a valid case that an audio output address is defined in
                    // audio_policy_configuration and no context is assigned to it.
                    // In such case, do not build a policy mix with zero rules.
                    continue;
                }
                CarAudioDeviceInfo info = infos.get(address);
                AudioFormat mixFormat = new AudioFormat.Builder()
                        .setSampleRate(info.getSampleRate())
                        .setEncoding(info.getEncodingFormat())
                        .setChannelMask(info.getChannelCount())
                        .build();
                AudioMixingRule.Builder mixingRuleBuilder = new AudioMixingRule.Builder();
                for (int usage : e.getValue()) {
                    mixingRuleBuilder.addRule(buildAttributesWithUsage(usage),
                            AudioMixingRule.RULE_MATCH_ATTRIBUTE_USAGE);
                }
                Log.i(CarLog.TAG_AUDIO, "carmedia mix: zone " + zone.getId() + " address "
                        + address + " usages " + e.getValue());
                AudioMix audioMix = new AudioMix.Builder(mixingRuleBuilder.build())
                        .setFormat(mixFormat)
                        .setDevice(info.getAudioDeviceInfo())
                        .setRouteFlags(AudioMix.ROUTE_FLAG_RENDER)
                        .build();
                builder.addMix(audioMix);
            }
        }
    }

"""

FOCUS_DECL_OLD = "    private static final int[][] sInteractionMatrix = {"
FOCUS_DECL_NEW = "    private static final int[][] sAospInteractionMatrix = {"

FOCUS_ADD = """
    // carmedia (круг 80): контекстов стало 17 (INVALID и 16 как у машины), а матрица AOSP 13x13
    // в старой нумерации. У машины своя матрица 24x24, но она индексируется типами фокуса Lixiang
    // (LiAudioFocusType), а не контекстами, переносить её нельзя. Разворачиваем матрицу AOSP:
    // каждый контекст берёт строку и столбец своего контекста AOSP, новые контексты берут строку
    // ближайшего: NOA_SOUND как VEHICLE_STATUS, MEDIA_FRONT, MEDIA_REAR и KARAOKE как MUSIC.
    private static final int[][] sInteractionMatrix = expandInteractionMatrixForLixiang();

    private static int aospContextFor(int context) {
        switch (context) {
            case CarAudioContext.NOA_SOUND: return 11;      // VEHICLE_STATUS в нумерации AOSP
            case CarAudioContext.EMERGENCY: return 9;
            case CarAudioContext.SAFETY: return 10;
            case CarAudioContext.VEHICLE_STATUS: return 11;
            case CarAudioContext.ANNOUNCEMENT: return 12;
            case CarAudioContext.MEDIA_FRONT:
            case CarAudioContext.MEDIA_REAR:
            case CarAudioContext.KARAOKE: return 1;         // MUSIC
            default: return context;                        // INVALID..SYSTEM_SOUND не сдвигались
        }
    }

    private static int[][] expandInteractionMatrixForLixiang() {
        int size = 0;
        for (int context : CarAudioContext.CONTEXTS) {
            size = Math.max(size, context + 1);
        }
        int[][] matrix = new int[size][size];
        for (int holder = 0; holder < size; holder++) {
            for (int request = 0; request < size; request++) {
                matrix[holder][request] =
                        sAospInteractionMatrix[aospContextFor(holder)][aospContextFor(request)];
            }
        }
        return matrix;
    }
"""

EMU_OLD_POLICY = "    device/generic/car/emulator/audio/audio_policy_configuration.xml:$(TARGET_COPY_OUT_VENDOR)/etc/audio_policy_configuration.xml \\"
EMU_NEW_POLICY = "    device/carmedia/lixiang/etc/audio/audio_policy_configuration.xml:$(TARGET_COPY_OUT_VENDOR)/etc/audio_policy_configuration.xml \\"
EMU_OLD_CAR = "    device/generic/car/emulator/audio/car_audio_configuration.xml:$(TARGET_COPY_OUT_VENDOR)/etc/car_audio_configuration.xml \\"
EMU_NEW_CAR = "    device/carmedia/lixiang/etc/audio/car_audio_configuration.xml:$(TARGET_COPY_OUT_VENDOR)/etc/car_audio_configuration.xml \\"
EMU_COMMENT_ANCHOR = "PRODUCT_COPY_FILES += \\\n    frameworks/native/data/etc/android.hardware.broadcastradio.xml"
EMU_COMMENT = """# carmedia (круг 80): разметка звука головы Lixiang (device/carmedia/lixiang/etc/audio) вместо
# эмуляторной. Подмена здесь, а не в нашем .mk: у PRODUCT_COPY_FILES побеждает первая запись.
"""


def patch_context():
    src = read(CONTEXT)
    if MARK in src:
        print("CarAudioContext.java: уже пропатчен, пропускаю")
        return
    for old, new, what in [(CTX_CONST_OLD, CTX_CONST_NEW, "константы контекстов"),
                           (CTX_ARRAY_OLD, CTX_ARRAY_NEW, "массив CONTEXTS"),
                           (CTX_NAMES_OLD, CTX_NAMES_NEW, "CONTEXT_NAMES"),
                           (CTX_VOICE_OLD, CTX_VOICE_NEW, "usage VOICE_COMMAND и CALL_RING"),
                           (CTX_SYS_OLD, CTX_SYS_NEW, "usage SYSTEM_SOUND"),
                           (CTX_ANN_OLD, CTX_ANN_NEW, "usage ANNOUNCEMENT"),
                           (CTX_LOOP_OLD, CTX_LOOP_NEW, "цикл USAGE_TO_CONTEXT"),
                           (CTX_INTDEF_OLD, CTX_INTDEF_NEW, "@IntDef AudioContext")]:
        src = replace_once(src, old, new, "CarAudioContext.java, " + what)
    CONTEXT.write_text(src, encoding="utf-8")
    print("CarAudioContext.java: контексты и usage как у машины (17 с INVALID)")


def patch_helper():
    src = read(HELPER)
    if MARK in src:
        print("CarAudioZonesHelper.java: уже пропатчен, пропускаю")
        return
    src = replace_once(src, HELPER_MAP_OLD, HELPER_MAP_NEW, "CarAudioZonesHelper.java, CONTEXT_NAME_MAP")
    src = replace_once(src, HELPER_LEGACY_OLD, HELPER_LEGACY_NEW, "CarAudioZonesHelper.java, LEGACY_CONTEXTS")
    HELPER.write_text(src, encoding="utf-8")
    print("CarAudioZonesHelper.java: имена play_noa, media_front, media_rear, bmk и LEGACY_CONTEXTS машины")


def patch_zone():
    src = read(ZONE)
    if "круг 80" in src:
        print("CarAudioZone.java: уже пропатчен, пропускаю")
        return
    src = replace_once(src, ZONE_OLD, ZONE_NEW, "CarAudioZone.java, validateVolumeGroups")
    ZONE.write_text(src, encoding="utf-8")
    print("CarAudioZone.java: повтор адреса в группах зоны теперь предупреждение")


def patch_validator():
    src = read(VALIDATOR)
    if MARK in src:
        print("CarAudioZonesValidator.java: уже пропатчен, пропускаю")
        return
    src = replace_once(src, VALIDATOR_OLD, VALIDATOR_NEW, "CarAudioZonesValidator.java")
    VALIDATOR.write_text(src, encoding="utf-8")
    print("CarAudioZonesValidator.java: повтор адреса между зонами теперь предупреждение")


def patch_routing():
    src = read(ROUTING)
    if MARK in src:
        print("CarAudioDynamicRouting.java: уже пропатчен, пропускаю")
        return
    if src.count(ROUTING_START) != 1 or src.count(ROUTING_END) != 1:
        fail("CarAudioDynamicRouting.java: не нашёл setupAudioDynamicRouting/buildAttributesWithUsage")
    a = src.index(ROUTING_START)
    b = src.index(ROUTING_END)
    if not a < b or ROUTING_MUST not in src[a:b]:
        fail("CarAudioDynamicRouting.java: блок setupAudioDynamicRouting не в ожидаемом виде")
    src = src[:a] + ROUTING_NEW + src[b:]
    ROUTING.write_text(src, encoding="utf-8")
    print("CarAudioDynamicRouting.java: один микс на адрес")


def patch_focus():
    src = read(FOCUS)
    if MARK in src:
        print("FocusInteraction.java: уже пропатчен, пропускаю")
        return
    src = replace_once(src, FOCUS_DECL_OLD, FOCUS_DECL_NEW, "FocusInteraction.java, объявление матрицы")
    a = src.index(FOCUS_DECL_NEW)
    end = src.find("\n    };\n", a)
    if end < 0:
        fail("FocusInteraction.java: не нашёл конец матрицы")
    body = src[a:end]
    rows = body.count("// Focus holder:")
    if rows != 13:
        fail("FocusInteraction.java: в матрице " + str(rows) + " строк, ожидалось 13 (AOSP 11)")
    end += len("\n    };\n")
    src = src[:end] + FOCUS_ADD + src[end:]
    FOCUS.write_text(src, encoding="utf-8")
    print("FocusInteraction.java: матрица фокуса развёрнута до 17x17")


def patch_emu_mk():
    src = read(EMU_MK)
    if MARK in src:
        print("car_emulator_audio.mk: уже пропатчен, пропускаю")
        return
    src = replace_once(src, EMU_OLD_POLICY, EMU_NEW_POLICY, "car_emulator_audio.mk, audio_policy_configuration")
    src = replace_once(src, EMU_OLD_CAR, EMU_NEW_CAR, "car_emulator_audio.mk, car_audio_configuration")
    src = replace_once(src, EMU_COMMENT_ANCHOR, EMU_COMMENT + EMU_COMMENT_ANCHOR, "car_emulator_audio.mk, блок PRODUCT_COPY_FILES")
    EMU_MK.write_text(src, encoding="utf-8")
    print("car_emulator_audio.mk: /vendor/etc берёт разметку машины из device/carmedia/lixiang/etc/audio")


def write_xml(path, text):
    if path.is_file() and path.read_text(encoding="utf-8") == text:
        print(str(path.relative_to(ROOT)) + ": уже на месте")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    print(str(path.relative_to(ROOT)) + ": записан, " + str(len(text.encode("utf-8"))) + " байт")


def main():
    attrs = read(ATTRS)
    if "carmedia: у Lixiang свои значения usage" not in attrs:
        fail("в AudioAttributes.java нет правки круга 47b (приём usage Lixiang). Без неё CarAudioService "
             "упадёт на setUsage(102..109) при старте. Сначала примени patch-r47b.py")
    if hashlib.sha256(CAR_XML_TEXT.encode("utf-8")).hexdigest() != CAR_XML_SHA256:
        fail("встроенная разметка машины не совпадает с дампом (sha256)")
    if LEGACY_SORTED != sorted(LEGACY_SORTED):
        fail("LEGACY_CONTEXTS не по возрастанию")

    print("проверка разметки без сборки:")
    check_layout(CAR_XML_TEXT, POLICY_XML_TEXT)
    print()

    write_xml(CAR_XML, CAR_XML_TEXT)
    write_xml(POLICY_XML, POLICY_XML_TEXT)
    patch_emu_mk()
    patch_context()
    patch_helper()
    patch_zone()
    patch_validator()
    patch_routing()
    patch_focus()

    print()
    print("Проверка после сборки:")
    print("  adb shell dumpsys car_service --services CarAudioService: главная зона из 9 групп,")
    print("    группа 5 'Context: NOA_SOUND -> Address: BUS07_NOA';")
    print("  в логе должны быть строки 'carmedia mix: zone 0 address BUS00_MEDIA ...' и")
    print("    'Address appears in two groups: BUS00_MEDIA' (предупреждение, как на машине);")
    print("  в логе НЕ должно быть: 'registerMix(): mix already registered', 'registerAudioPolicy failed',")
    print("    'Some contexts are not assigned to group', 'does not belong to any configured output device',")
    print("    'getVolumeGroup: groupId -1' (строка заплатки круга 74) от com.chehejia.car.vehiclehealth.")


# LEGACY_CONTEXTS после правки, в числах (проверка упорядоченности для Arrays.binarySearch)
LEGACY_SORTED = CAR_LEGACY

if __name__ == "__main__":
    main()
