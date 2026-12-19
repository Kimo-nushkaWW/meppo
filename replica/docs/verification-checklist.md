# Verification Before Completion

- Новая панель `replica/modules/*.qml` зарегистрирована в `replica/shell.qml` (или `custom_modules.json`) и реализует `closeRequested()`.
- Все объявленные `property`, сигналы и функции реально используются в UI/логике (нет пустых заготовок).
- Правки NixOS/Niri проверены с учётом обоих хостов (`ninkear` и `sicily`), а в ответ не утекли служебные данные.
