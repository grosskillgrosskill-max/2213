# -*- coding: utf-8 -*-
"""Сборка обновления раунда 34: полный комплект app/, Обновление.bat,
README.txt и «Что изменилось.txt» — в build/r34_update и в download/.

Раунд 34 — «Чистая карточка периодичности; честные границы текста»:
  — из уведомления о задаче с «Периодичностью» убрана статичная
    подсказка про зелёный и красный кружки: про кнопки рассказывает
    только наведение, карточка молчит и остаётся короткой;
  — проверены все отрисовки: длинные строки карточек (расписание,
    «Период: с … по …», подпись времени) переносятся, а не бреются
    краем окна; окно панели подстраивает высоту под форму ввода —
    низ списка не срезается.
"""
import os
import shutil
import zipfile

BASE = "/home/z/my-project/napominalka"
SRC_APP = os.path.join(BASE, "app")
PREV = os.path.join(BASE, "build", "r33_update")
OUT = os.path.join(BASE, "build", "r34_update")
DL = "/home/z/my-project/download"
SHOTS = DL
ZIP_NAME = "Напоминалка_полное_обновление_границы_текста.zip"

if os.path.exists(OUT):
    shutil.rmtree(OUT)
os.makedirs(OUT)

# --- полный код: вся папка app целиком, без кэша ---
shutil.copytree(
    SRC_APP, os.path.join(OUT, "app"),
    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
shutil.copy(os.path.join(PREV, "Обновление.bat"),
            os.path.join(OUT, "Обновление.bat"))

# --- README: правки раунда 34 ---
with open(os.path.join(PREV, "README.txt"), encoding="utf-8-sig") as handle:
    readme = handle.read()

OLD_NEW = []

# 1) уведомление о периодичности: карточка молчит про кнопки
OLD_NEW.append((
    "  Оба — одним щелчком, без комментария; подсказки при наведении\n"
    "  объясняют это прямо. Карточка уходит сама через 15 минут —",
    "  Оба — одним щелчком, без комментария. Сама карточка молчит:\n"
    "  статичной надписи про кнопки в уведомлении НЕТ — про каждый\n"
    "  кружок рассказывает подсказка при наведении. Карточка уходит\n"
    "  сама через 15 минут —"))

# 2) новый раздел про честный перенос длинных строк
OLD_NEW.append((
    "ПРИОРИТЕТ ВЫБОРА. «В течении», «Период» и «Периодичность»\n"
    "сильнее меток «Напомнить:»: выбран любой из них — метка\n"
    "остаётся подсвеченной, но во внимание не принимается. Вместе\n"
    "они не выбираются: настройте ОДИН параметр — новый выбор сам\n"
    "снимет прежний. После создания задачи все три сбрасываются —\n"
    "точное расписание было нужно одной задаче.",
    "ПРИОРИТЕТ ВЫБОРА. «В течении», «Период» и «Периодичность»\n"
    "сильнее меток «Напомнить:»: выбран любой из них — метка\n"
    "остаётся подсвеченной, но во внимание не принимается. Вместе\n"
    "они не выбираются: настройте ОДИН параметр — новый выбор сам\n"
    "снимет прежний. После создания задачи все три сбрасываются —\n"
    "точное расписание было нужно одной задаче.\n"
    "\n"
    "ДЛИННЫЕ СТРОКИ — ЧЕСТНЫЙ ПЕРЕНОС. Информационные строки\n"
    "карточек (расписание «Периодичность: …», «Период: с … по …»,\n"
    "«В течении», подпись времени «напомнить …» и «просрочено —\n"
    "было …») не бреются краем окна: не влезли — перенеслись\n"
    "на новую строку. То же в окне уведомлений. Окно панели\n"
    "подстраивает высоту под форму ввода: когда в «Доп.\n"
    "параметрах» появляется строка расписания или красная строка\n"
    "«Не корректный выбор», список НЕ сжимается — низ вкладки\n"
    "всегда виден целиком."))

for old, new in OLD_NEW:
    if old not in readme:
        raise SystemExit("README: не найден фрагмент:\n" + old[:80])
    readme = readme.replace(old, new)

with open(os.path.join(OUT, "README.txt"), "w", encoding="utf-8-sig") as handle:
    handle.write(readme)

# --- «Что изменилось.txt» — уже написан в корне проекта ---
shutil.copy(os.path.join(BASE, "Что изменилось.txt"),
            os.path.join(OUT, "Что изменилось.txt"))

# --- скриншоты раунда в комплект ---
shots_dir = os.path.join(OUT, "скриншоты")
os.makedirs(shots_dir, exist_ok=True)
for name in sorted(os.listdir(SHOTS)):
    if name.startswith("r34_") and name.endswith(".png"):
        shutil.copy(os.path.join(SHOTS, name),
                    os.path.join(shots_dir, name))

# --- архив в download/ ---
zip_path = os.path.join(DL, ZIP_NAME)
if os.path.exists(zip_path):
    os.remove(zip_path)
with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
    for root, _dirs, files in os.walk(OUT):
        for name in files:
            full = os.path.join(root, name)
            arc = os.path.relpath(full, OUT)
            zf.write(full, arc)

# --- README и «Что изменилось» — в корень download ---
shutil.copy(os.path.join(OUT, "README.txt"),
            os.path.join(DL, "README.txt"))
shutil.copy(os.path.join(OUT, "Что изменилось.txt"),
            os.path.join(DL, "Что изменилось.txt"))

print("app files:", sum(len(files) for _r, _d, files in os.walk(OUT)))
print("zip:", zip_path, os.path.getsize(zip_path), "bytes")
print("done")
