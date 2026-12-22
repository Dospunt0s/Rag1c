"""Доступ к GigaChat. Ключ и токен используются только в текущем запросе."""
from http.client import HTTPSConnection, HTTPException
from uuid import uuid4
import json
import re
import ssl
from analysis import DATA, books

AUTH = '/api/v2/oauth'
MODELS = '/v1/models'
CHAT = '/v1/chat/completions'
STAGES = {AUTH:'Авторизация',MODELS:'Список моделей',CHAT:'Генерация ответа'}

class GigaError(Exception):
    def __init__(self, path, detail, status=None):
        self.status = status
        code = f' (HTTP {status})' if status else ''
        super().__init__(f'{STAGES[path]}{code}. {detail}')

def http_error(path, status):
    if status==404:
        if path==CHAT:
            return 'Сервис не нашёл модель или адрес генерации. Проверьте доступные модели в настройках.'
        return 'Сервис не нашёл адрес запроса. Замена ключа не требуется.'
    if path==AUTH and status in (400,401,403):
        return 'Проверьте, что скопирован ключ авторизации из проекта для физических лиц, а не Client ID.'
    return {400:'Сервис отклонил параметры запроса.',
            401:'Сервис не принял полученный токен доступа.',
            402:'Проверьте остаток токенов выбранной модели в личном кабинете.',
            403:'У проекта нет доступа к этой операции.',
            413:'Слишком большой объём данных для ответа.',
            422:'Модель отклонила формат или объём запроса.',
            429:'Слишком много запросов. Подождите немного и повторите вопрос.'}.get(
                status,'Сервис временно недоступен. Повторите попытку позже.')

def request(path, headers, body=None):
    host = 'ngw.devices.sberbank.ru:9443' if path==AUTH else 'api.giga.chat'
    context = ssl.create_default_context()
    context.load_verify_locations(cafile=str(DATA/'ca_bundle.pem'))
    conn = HTTPSConnection(host,context=context,timeout=45 if path==CHAT else 12)
    try:
        conn.request('GET' if body is None else 'POST',path,body,
                     {'Accept':'application/json',**headers})
        response = conn.getresponse()
        if response.status!=200:
            raise GigaError(path,http_error(path,response.status),response.status)
        data = json.load(response)
        if not isinstance(data,dict):
            raise ValueError
        return data
    except ssl.SSLCertVerificationError:
        raise GigaError(path,'Не удалось проверить сертификат сервера. Проверьте дату и время компьютера.') from None
    except TimeoutError:
        raise GigaError(path,'Сервер не ответил вовремя. Повторите попытку позже.') from None
    except (OSError,HTTPException):
        raise GigaError(path,f'Не удалось подключиться к {host}. Проверьте сеть.') from None
    except (ValueError,TypeError):
        raise GigaError(path,'Сервер вернул неожиданный формат данных.') from None
    finally:
        conn.close()

def authorize(key):
    key = re.sub(r'^(?:Authorization:\s*)?Basic\s+', '', key.strip(), flags=re.I)
    key = ''.join(key.split())
    if not key or not re.fullmatch(r'[A-Za-z0-9+/_=-]+',key):
        raise GigaError(AUTH,'Вставьте Authorization key целиком без кавычек.')
    auth = request(AUTH,{'Authorization':'Basic '+key,'RqUID':str(uuid4()),
                         'Content-Type':'application/x-www-form-urlencoded'},b'scope=GIGACHAT_API_PERS')
    if not isinstance(auth.get('access_token'),str) or not auth['access_token']:
        raise GigaError(AUTH,'Сервер не вернул токен доступа.')
    return {'Authorization':'Bearer '+auth['access_token']}

def available_models(headers):
    # Берём именно идентификаторы проекта. Модели для эмбеддингов не ведут диалог.
    items = request(MODELS,headers).get('data')
    if not isinstance(items,list):
        raise GigaError(MODELS,'Сервис не вернул список моделей.')
    models = []
    for item in items:
        name = item.get('id') if isinstance(item,dict) else None
        if not isinstance(name,str) or not name.strip():
            continue
        if 'gigachat' in name.lower() and not re.search('embed|rerank|moderation|guard|image|preview|aigc',name,re.I):
            if name not in models:
                models.append(name)
    if not models:
        raise GigaError(MODELS,'Ключ принят, но в списке нет доступной чат-модели GigaChat.')
    # Сначала базовые модели с явной версией. Общий псевдоним может устареть.
    def priority(name):
        lower = name.lower()
        premium = any(s in lower for s in ('pro','max','ultra','plus','large'))
        return (premium,lower=='gigachat','lite' not in lower, 'latest' in lower)
    return sorted(models,key=priority)

def check_connection(key):
    return available_models(authorize(key))

def generate(key,question,answer,selected=''):
    headers = authorize(key)
    models = available_models(headers)
    if selected and selected not in models:
        raise GigaError(MODELS,'Выбранная модель больше не доступна. В настройках выберите автоматический подбор.')
    facts = {k:answer.get(k) for k in ('scope','text','note','columns','rows')}
    facts['documents'] = [books[k] for k in answer['books']]
    instructions = ('Ты аналитик учебной компании. Ответь по-русски кратко, обычным текстом. '
        'Опирайся только на предоставленные данные. Не меняй суммы и не придумывай причин. '
        'Если просят перечислить клиентов, перечисли всех из таблицы. Сообщи, если сведений мало.')
    messages = [dict(role='system',content=instructions),
                dict(role='user',content=question+'\nДанные для ответа:\n'+json.dumps(facts,ensure_ascii=False))]
    # Повторяем только при 404. При ошибке баланса или тайм-ауте повторных списаний не рискуем делать.
    choices = [selected] if selected else models[:2]
    for i,model in enumerate(choices):
        body = json.dumps(dict(model=model,stream=False,messages=messages),ensure_ascii=False).encode()
        try:
            response = request(CHAT,{**headers,'Content-Type':'application/json'},body)
        except GigaError as e:
            if e.status!=404:
                raise
            if i+1<len(choices):
                continue
            raise GigaError(CHAT,'Не удалось получить ответ от '+', '.join(choices)+'. Проверьте выбор модели в настройках.',404) from None
        try:
            choice = response['choices'][0]
            text = choice['message']['content']
            if not isinstance(text,str) or not text.strip():
                raise ValueError
        except (KeyError,IndexError,TypeError,ValueError):
            raise GigaError(CHAT,'Сервис вернул пустой или непонятный ответ.') from None
        return text,model
