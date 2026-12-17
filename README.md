# חוסם התוכנות

מהדורה חדשה ונקייה המבוססת על הפרויקט המקורי [Gexos/window-guard](https://github.com/Gexos/window-guard), ברישיון MIT.

## מצב הפרויקט

זהו ענף בנייה מחדש. הממשק נכתב מחדש ב-PySide6, אחסון ההגדרות אטומי, וקוד ה-PIN נשמר כנגזרת PBKDF2 עם salt אקראי — לא כטקסט גלוי.

**אין להשתמש במהדורה זו להגנה קריטית עדיין.** מנגנון Guardian והצגת בקשת PIN לתוכנה מוגנת נמצאים בפיתוח ובבדיקות; יש לבדוק התנהגות מול תוכנות שונות לפני הפצה יציבה.

## פיתוח

- Python 3.10+
- Windows 10/11

```powershell
py -m pip install -r requirements.txt
py -m app.main
```

## בדיקות

```powershell
py -m unittest discover -s tests -v
```

## קרדיט ורישיון

מבוסס על Window Guard מאת Gexos. שומר על ייחוס המקור; רישיון MIT. ראו LICENSE.
