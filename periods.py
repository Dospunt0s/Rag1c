"""Как из текста вопроса получить одну или несколько пар дат."""
import re
from calendar import monthrange
from datetime import date, datetime

FIRST, LAST = '2025-01-01', '2026-11-30'
MONTHS = 'январ феврал март апрел ма[йяею] июн июл август сентябр октябр ноябр декабр'.split()
MONTH = r'\b(' + '|'.join(MONTHS) + r')\w*'
ORDERS = ['перв', 'втор', 'трет', 'четверт']
ROMAN = ['i', 'ii', 'iii', 'iv']
UNIT = r'\b([1-4]|iv|i{1,3}|(?:перв|втор|трет|четверт)\w*)(?:-?[йеяго]+)?\s*(кв(?:артал\w*|\.)?|полугод\w*)'

def fmt(s):
    return '.'.join(reversed(s[:10].split('-')))

def span(start, end):
    return fmt(start) + ' — ' + fmt(end)

def month_range(y, m, length=1):
    end = m + length - 1
    return date(y,m,1).isoformat(), date(y,end,monthrange(y,end)[1]).isoformat()

def periods(q):
    # Разворачиваем короткие записи «1 и 2 квартал» и «с 1 по 15 марта».
    q = re.sub(r'\b(\d)\s+(и|по)\s+(\d)\s+(квартал\w*|кв\.?|полугод\w*)',
               r'\1 \4 \2 \3 \4', q)
    if re.search(r'\b(?:[05-9]|\d{2})(?:-й)?\s*(?:квартал|кв\b|полугод)',q):
        raise ValueError('Неверный номер периода')
    q = re.sub(r'\b(\d{1,2})\s*(?:по|до|[-–—])\s*(\d{1,2})\s+(' + MONTH + r')',
               r'\1 \3 по \2 \3', q)
    dates = re.findall(r'\b\d{1,2}\.\d{1,2}\.\d{4}\b',q)
    if dates:
        days = [datetime.strptime(s,'%d.%m.%Y').date().isoformat() for s in dates]
        return [(days[0], days[-1])]
    if 'последний месяц' in q or 'прошлый месяц' in q:
        return [('2026-11-01','2026-11-30')]
    years = list(re.finditer(r'\b20\d\d\b', q))
    def year_at(pos):
        if not years:
            return 2025 if 'прошл' in q and 'год' in q else 2026
        return int(min(years,key=lambda y:min(abs(y.start()-pos),abs(y.end()-pos))).group())
    intervals = []
    for match in re.finditer(UNIT,q):
        num,unit = match.groups()
        if num.isdigit():
            n = int(num)
        elif num in ROMAN:
            n = ROMAN.index(num)+1
        else:
            n = next(i+1 for i,w in enumerate(ORDERS) if num.startswith(w))
        size = 3 if unit.startswith('кв') else 6
        intervals.append(month_range(year_at(match.end()), 1+(n-1)*size, size))
    months = list(re.finditer(MONTH,q))
    for match in months:
        m = next(i+1 for i,w in enumerate(MONTHS) if re.fullmatch(w, match[1]))
        day = re.search(r'\b([0-3]?\d)\s*$',q[:match.start()])
        y = year_at(match.end())
        if day:
            d = date(y,m,int(day[1])).isoformat()
            intervals.append((d,d))
        else:
            intervals.append(month_range(y,m))
    if intervals:
        if len(intervals)==2 and re.search(r'\s(?:по|до)\s|[а-я0-9]\s*[-–—]\s*[а-я]',q) and 'сравн' not in q:
            return [(intervals[0][0],intervals[-1][1])]
        if len(intervals)==1 and len(years)==2 and 'сравн' in q:
            a,b = intervals[0]
            return [(y.group()+a[4:],y.group()+b[4:]) for y in years]
        return intervals
    if years:
        return [month_range(int(y.group()),1,12) for y in years]
    if 'этом год' in q or 'текущ' in q:
        return [month_range(2026,1,12)]
    if 'прошл' in q and 'год' in q:
        return [month_range(2025,1,12)]
    return [(FIRST,LAST)]
