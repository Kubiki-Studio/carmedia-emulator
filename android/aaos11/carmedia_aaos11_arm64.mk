# SPDX-License-Identifier: Apache-2.0
# Goldfish inheritance follows sdk_phone_arm64.mk (AOSP, Copyright 2009).
PRODUCT_PACKAGE_OVERLAYS := device/generic/car/common/overlay
EMULATOR_VENDOR_NO_SENSORS := true
$(call inherit-product, device/generic/car/emulator/aosp_car_emulator.mk)

# Use the Goldfish partition layout, not the generic_arm64 board.
QEMU_USE_SYSTEM_EXT_PARTITIONS := true
PRODUCT_USE_DYNAMIC_PARTITIONS := true
$(call inherit-product, $(SRC_TARGET_DIR)/product/core_64_bit_only.mk)
$(call inherit-product, $(SRC_TARGET_DIR)/product/mainline_system.mk)
$(call inherit-product, $(SRC_TARGET_DIR)/product/handheld_system_ext.mk)
$(call inherit-product, $(SRC_TARGET_DIR)/product/telephony_system_ext.mk)
$(call inherit-product, $(SRC_TARGET_DIR)/product/aosp_product.mk)
$(call inherit-product-if-exists, device/generic/goldfish/arm64-vendor.mk)
$(call inherit-product, $(SRC_TARGET_DIR)/product/emulator_vendor.mk)
$(call inherit-product, $(SRC_TARGET_DIR)/board/emulator_arm64/device.mk)
PRODUCT_ARTIFACT_PATH_REQUIREMENT_ALLOWED_LIST += root/init.zygote64.rc
PRODUCT_PACKAGES += android.hardware.configstore@1.1-service
PRODUCT_PACKAGES += LiMeshBridge
EMULATOR_VENDOR_NO_SOUND := true

PRODUCT_NAME := carmedia_aaos11_arm64
PRODUCT_DEVICE := aaos11
PRODUCT_BRAND := Android
PRODUCT_MODEL := CarMedia Open AAOS 11
