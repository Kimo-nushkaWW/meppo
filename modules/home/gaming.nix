{pkgs, ...}: {
  home.packages = with pkgs; [
    (bottles.override { removeWarningPopup = true; }) # Универсальный менеджер префиксов для Windows-софта
    lutris  # Комбайн для игр (GOG, Epic, локальные)
    heroic  # Лаунчер для Epic Games и GOG
    protonup-qt # Удобная установка Proton-GE и Wine-GE
    mangohud # Оверлей с FPS и нагрузкой
    wineWow64Packages.stagingFull # Wine с поддержкой 64 и 32 бит
    winetricks # Скрипты для установки библиотек в Wine
  ];
}
