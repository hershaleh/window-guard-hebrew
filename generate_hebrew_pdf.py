from __future__ import annotations

import html
from pathlib import Path

from bidi.algorithm import get_display
from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT, TA_LEFT, TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, PageBreak, KeepTogether

ROOT = Path(__file__).resolve().parent
OUTPUT = ROOT / "WindowGuard_Help.pdf"

font_candidates = [
    (Path(r"C:\Windows\Fonts\arial.ttf"), Path(r"C:\Windows\Fonts\arialbd.ttf")),
    (Path(r"C:\Windows\Fonts\segoeui.ttf"), Path(r"C:\Windows\Fonts\segoeuib.ttf")),
    (Path(r"C:\Windows\Fonts\tahoma.ttf"), Path(r"C:\Windows\Fonts\tahomabd.ttf")),
]
font_pair = next(((regular, bold) for regular, bold in font_candidates if regular.exists()), None)
if not font_pair:
    raise FileNotFoundError("No suitable Hebrew TrueType font was found in Windows Fonts.")
regular, bold = font_pair
pdfmetrics.registerFont(TTFont("Hebrew", str(regular)))
pdfmetrics.registerFont(TTFont("Hebrew-Bold", str(bold if bold.exists() else regular)))

styles = getSampleStyleSheet()
title = ParagraphStyle("HebrewTitle", parent=styles["Title"], fontName="Hebrew-Bold", fontSize=22, leading=29, alignment=TA_RIGHT, textColor=colors.HexColor("#17324d"), spaceAfter=7*mm)
subtitle = ParagraphStyle("HebrewSubtitle", parent=styles["Normal"], fontName="Hebrew", fontSize=10, leading=15, alignment=TA_RIGHT, textColor=colors.HexColor("#586575"), spaceAfter=6*mm)
h2 = ParagraphStyle("HebrewH2", parent=styles["Heading2"], fontName="Hebrew-Bold", fontSize=14, leading=19, alignment=TA_RIGHT, textColor=colors.HexColor("#145d8f"), spaceBefore=5*mm, spaceAfter=2*mm, keepWithNext=True)
body = ParagraphStyle("HebrewBody", parent=styles["BodyText"], fontName="Hebrew", fontSize=10.3, leading=16, alignment=TA_RIGHT, spaceAfter=2.2*mm)
bullet = ParagraphStyle("HebrewBullet", parent=body, rightIndent=4*mm, leftIndent=0, firstLineIndent=0)
code = ParagraphStyle("Code", parent=body, fontName="Courier", fontSize=9, alignment=TA_LEFT, leftIndent=5*mm, rightIndent=5*mm, backColor=colors.HexColor("#f0f3f6"), borderPadding=5, spaceBefore=1*mm, spaceAfter=3*mm)
note = ParagraphStyle("Note", parent=body, backColor=colors.HexColor("#fff4df"), borderColor=colors.HexColor("#ca963c"), borderWidth=0.8, borderPadding=8, spaceBefore=2*mm, spaceAfter=3*mm)

story = []
def rtl(text: str) -> str:
    return html.escape(get_display(text, base_dir="R"))

def P(text: str, style=body):
    story.append(Paragraph(rtl(text), style))

def H(text: str):
    story.append(Paragraph(rtl(text), h2))

def B(text: str):
    story.append(Paragraph(rtl("• " + text), bullet))

def C(text: str):
    story.append(Paragraph(html.escape(text), code))

P("חוסם התוכנות — מדריך למשתמש", title)
P("גרסה 0.6.1 · ממשק עברי · מבוסס על Window Guard מאת Giorgos Xanthopoulos (gexos).", subtitle)
P("חוסם התוכנות הוא כלי ל-Windows שמסתיר חלונות של תוכנות שבחרת להגן עליהן, ומציג אותם מחדש לאחר הזנת קוד סודי.", body)
P("חשוב: זהו כלי פרטיות ונוחות, ולא תכונת אבטחה של Windows. התוכנה המוגנת עדיין מופעלת ברקע, והחלון עשוי להופיע לרגע לפני הסתרתו. בגרסת EXE רכיב BackgroundSupport מנטר ומסתיר חלונות גם כשהממשק נסגר, ומפעיל מחדש את הממשק אם הוא מסתיים. משתמש שיכול לסיים גם את BackgroundSupport או לשנות את קובצי ההגדרות עדיין עשוי לעקוף את ההגנה.", note)

H("1. דרישות")
B("Windows 10 או Windows 11.")
B("קובץ EXE מוכן: אין צורך להתקין Python.")
B("הרצה מקוד המקור: Python 3.10 ומעלה, והחבילות pystray ו-Pillow.")
P("התקנת התלויות:")
C("python -m pip install -r requirements.txt")

H("2. הפעלת התוכנה")
P("בגרסה המוכנה יש להפעיל את ChosemHaTochnayot.exe. מקוד המקור אפשר להפעיל את run_window_guard.bat או להריץ:")
C("python window_guard.py")
P("החלון הראשי מציג את רשימת התוכנות המוגנות, מצב הנעילה שלהן והאם הן פועלות כעת.")

H("3. הוספת תוכנה להגנה")
P("1. פתח את התוכנה שברצונך להגן עליה.")
P("2. בחוסם התוכנות לחץ על הוספת תוכנה פעילה.")
P("3. בחר את החלון המתאים. בדוק את שם קובץ ההפעלה ואת הנתיב שלו.")
P("4. לחץ על הוספת התוכנה שנבחרה.")
P("אפשר גם לבחור קובץ EXE דרך בחירת קובץ EXE. בדרך כלל בחירת תוכנה שכבר פועלת מדויקת יותר.")
P("Firefox Portable: יש לבחור את firefox.exe, ולא את FirefoxPortable.exe.")

H("4. הגדרת קוד סודי")
P("פתח כלים ← הגדרת קוד סודי / שינוי קוד. הגדר קוד באורך 4 עד 64 תווים. אפשר להשתמש במספרים, באותיות ובסימנים. יש להקליד את הקוד פעמיים בשני שדות המופיעים יחד, כדי לאמת שההקלדה זהה. אפשר להציג את הקוד בזמן ההקלדה באמצעות תיבת הסימון.")
P("כדי לשנות קוד קיים, יש להזין תחילה את הקוד הנוכחי. רווחים בתחילת הקוד ובסופו מוסרים, ותווים Unicode מנורמלים כדי למנוע הבדלים בלתי נראים.")
P("הקוד נשמר כגיבוב PBKDF2 עם Salt אקראי, ולא כטקסט גלוי.")

H("5. נעילה ופתיחה")
P("תוכנות שנוספו לרשימה מתחילות במצב נעולה. כאשר חוסם התוכנות מזהה חלון של תוכנה נעולה, הוא מסתיר אותו ומציג בקשת קוד סודי. לאחר הזנת הקוד הנכון החלון מוצג מחדש.")
B("נעילת התוכנה שנבחרה: נועל את התוכנה המסומנת.")
B("נעילת הכול כעת: נועל את כל התוכנות המוגנות.")
B("לאחר סגירה מלאה של תוכנה שנפתחה, היא ננעלת מחדש אוטומטית.")
P("סגירת חלון בודד אינה תמיד מספיקה: יש תוכנות שמשאירות תהליכים פעילים ברקע.")

H("6. אזור ההודעות והפעלה עם Windows")
P("אם האפשרות לסגור את החלון הראשי לאזור ההודעות פעילה, לחיצה על X תסתיר את החלון אך תשאיר את חוסם התוכנות פועל ליד השעון. לחיצה ימנית על הסמל מציגה אפשרויות להצגת החלון, לנעילת כל התוכנות וליציאה.")
P("אפשר להפעיל את חוסם התוכנות עם Windows דרך כלים ← הגדרות או באמצעות תיבת הסימון בחלון הראשי. ניתן גם להגדיר שההפעלה תהיה ממוזערת.")

H("7. הגדרות")
B("הפעלה עם Windows: מוסיפה או מסירה רשומת הפעלה לחשבון Windows הנוכחי.")
B("סגירת החלון לאזור ההודעות: מסתירה את החלון הראשי במקום לסגור את התוכנה.")
B("הפעלה ממוזערת: מפעילה את חוסם התוכנות ללא הצגת החלון הראשי.")
B("אישור לפני הסרה: מבקשת אישור לפני הסרת תוכנה מהרשימה המוגנת.")
B("קיצור מקשים Ctrl+Shift+L: נועל את כל התוכנות. כבוי כברירת מחדל.")
B("תדירות בדיקה: 250, 350, 500 או 1000 אלפיות השנייה. ברירת המחדל המומלצת היא 350.")

H("8. אבחון תקלות")
P("אם תוכנה אינה מזוהה, פתח כלים ← אבחון. החלון מציג תהליכים, מזהים, כותרות חלונות ונתיבים. אפשר להעתיק את הדוח או לשמור אותו בקובץ TXT.")
P("פרטיות: דוח האבחון עשוי להכיל את שם המשתמש שלך, שמות מסמכים, כותרות חלונות ונתיבי קבצים. בדוק אותו לפני שיתוף.", note)

H("9. בניית קובץ EXE")
P("ב-Windows הפעל את build_window_guard.bat. הסקריפט מתקין את תלויות הבנייה, מפעיל את PyInstaller ומעתיק את קובצי העזרה לתיקיית dist. יש להשאיר את קובצי העזרה לצד קובץ ה-EXE.")

H("10. איפה נשמרות ההגדרות?")
C("%APPDATA%\\WindowGuard\\config.json")
P("הקובץ מכיל את רשימת התוכנות, ההעדפות ונתוני אימות הקוד. אין לשתף אותו בפומבי.")

H("11. שכחת את הקוד הסודי")
P("אין אפשרות לשחזר את הקוד המקורי. כדי לאפס את התוכנה יש לסגור את חוסם התוכנות ולמחוק את הקובץ config.json שבתיקייה שלעיל. פעולה זו מוחקת גם את רשימת התוכנות המוגנות ואת ההגדרות.")

H("12. מגבלות אבטחה")
P("חוסם התוכנות מסתיר חלונות בלבד. הוא אינו חוסם את הפעלת התהליך עצמו ואינו מונע ממשתמש בעל הרשאות מתאימות לסיים את התוכנה, לשנות את קובץ ההגדרות או לפתוח את התוכנה בדרך אחרת. להגנה על המחשב כולו יש להשתמש בנעילת Windows ובחשבונות משתמש מאובטחים.")

H("13. מקור ורישיון")
P("הגרסה העברית: github.com/hershaleh/window-guard-hebrew")
P("הפרויקט המקורי: github.com/Gexos/window-guard")
P("רישיון MIT.")

def footer(canvas, doc):
    canvas.saveState()
    canvas.setFont("Hebrew", 8)
    canvas.setFillColor(colors.HexColor("#667085"))
    canvas.drawRightString(A4[0] - 18*mm, 12*mm, "חוסם התוכנות · מדריך בעברית · hershaleh")
    canvas.drawString(18*mm, 12*mm, str(doc.page))
    canvas.restoreState()

doc = SimpleDocTemplate(
    str(OUTPUT), pagesize=A4,
    rightMargin=19*mm, leftMargin=19*mm,
    topMargin=18*mm, bottomMargin=20*mm,
    title="חוסם התוכנות — מדריך למשתמש",
    author="hershaleh",
)
doc.build(story, onFirstPage=footer, onLaterPages=footer)
print(f"Created {OUTPUT}")
