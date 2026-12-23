# Claude Code Token Meter · عدّاد توكنز كلود كود

Shows the tokens and estimated cost of every prompt you write in Claude Code, on a local page that updates while you work. Needs only Python 3.8+: no API key and no packages. Everything stays on your computer: it only reads Claude Code's logs and sends nothing out. The page is in Arabic.

[English](#english) · [العربية](#العربية)

## English

**For each prompt:** total tokens, cost, number of requests, new input, cache writes, cache reads and output. Click a prompt to see every request with its model, tools and thinking tokens. Filters, search and CSV export are included.

### Windows

1. Install [Python](https://www.python.org/downloads/) and tick "Add python.exe to PATH".
2. On this page choose **Code → Download ZIP**, then unzip it to a permanent folder.
3. Double-click `start.bat`. The page opens at http://127.0.0.1:8787. Closing the black window stops the tool.

If Windows shows a warning, choose More info, then Run anyway.

| File | What it does |
|---|---|
| `start.bat` | Runs it until you close the window |
| `autostart-on.bat` | Runs it in the background, now and at every sign-in |
| `autostart-off.bat` | Stops it and removes it from startup |

If you move the folder, run `autostart-on.bat` again.

### macOS and Linux (not tested yet)

```sh
python3 token_meter.py          # run it
python3 autostart.py on         # run at sign-in; "off" to undo
```

### What it counts

- Claude Code on this computer: the terminal, the desktop app's Code tab, and the VS Code and JetBrains extensions.
- Not regular Claude chats (web, mobile, the Chat tab), and not cloud sessions.
- Cost is an estimate at API prices from 2026-12-24, not your subscription bill. To add a model, edit `PRICES` in `token_meter.py`.

Tests: `python -m unittest`

This is an unofficial tool, not made or endorsed by Anthropic.

## العربية

<div dir="rtl">

بيعرض استهلاك التوكنز والتكلفة التقديرية لكل برومت بتكتبه بـ Claude Code، وبيتحدّث وانت عم تشتغل. كل شي بيضل على جهازك: الأداة بتقرا السجلات بس، وما بتبعت شي لبرّا.

### ويندوز

1. نزّل [Python](https://www.python.org/downloads/) وفعّل خيار "Add python.exe to PATH" وقت التنصيب.
2. من هالصفحة اختار **Code ثم Download ZIP**، وفك الضغط بمكان ثابت.
3. انقر مرتين على `start.bat`. الصفحة بتفتح لحالها، والأداة بتوقف لما تسكّر النافذة السودا.

إذا طلع تحذير من ويندوز: More info ثم Run anyway.

- ملف `autostart-on.bat` بيشغّلها بالخلفية بدون نافذة، وكل ما تسجّل دخولك.
- ملف `autostart-off.bat` بيوقفها وبيلغي التشغيل التلقائي.
- إذا نقلت المجلد، شغّل `autostart-on.bat` مرة تانية.

### ماك ولينكس (لسا ما انجرّبت عليهم)

افتح الطرفية جوّا المجلد واكتب `python3 token_meter.py`. للتشغيل التلقائي `python3 autostart.py on`، وللإلغاء `python3 autostart.py off`.

### شو بتحسب

- بتحسب Claude Code على هالجهاز: الطرفية، تبويب Code بتطبيق سطح المكتب، وإضافات VS Code و JetBrains.
- ما بتحسب محادثات كلود العادية (الموقع والموبايل وتبويب Chat) ولا الجلسات السحابية.
- التكلفة تقدير بأسعار الـ API بتاريخ 2026-12-24، مو فاتورة اشتراكك. لإضافة موديل عدّل `PRICES` بملف `token_meter.py`.

أداة غير رسمية، مو من Anthropic.

</div>
