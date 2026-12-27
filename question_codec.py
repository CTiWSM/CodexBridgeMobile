"""Only Codex asynchronous agent questions and exact, whole user reply envelopes.

This is intentionally independent of tool approval, credential and elicitation requests.
No actions are inferred from rendered Markdown, typed chat text or matching answers alone.
"""
from __future__ import annotations
import json
import re
from dataclasses import dataclass

OPEN='<send_user_message_question_reply>'
CLOSE='</send_user_message_question_reply>'
TAG='request_user_input_async'
MAX_QUESTIONS=3
MAX_REPLY=4000

def compact(value):
    return json.dumps(value,ensure_ascii=False,separators=(',',':'),allow_nan=False)

def clean_string(value,limit):
    return (isinstance(value,str) and bool(value.strip()) and len(value)<=limit
            and not re.search(r'[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff]',value))

def question_key(item,index):
    return compact([TAG,item,index])

def model_question(title):
    return title.encode('utf8')[:512].decode('utf8','ignore').replace('\r',' ')

@dataclass(frozen=True)
class Question:
    title:str
    options:tuple

def is_async(item):
    return item.get('type')=='agentMessage' and item.get('delivery')=='async' and bool(item.get('questions'))

def extract_questions(item):
    if not is_async(item):return ()
    ident=item.get('id')
    raw=item.get('questions')
    if not isinstance(ident,str) or not re.fullmatch(r'[A-Za-z0-9._:-]{1,380}',ident):return ()
    if not isinstance(raw,list) or not 1<=len(raw)<=MAX_QUESTIONS:return ()
    result=[]
    for field in raw:
        if not isinstance(field,dict) or not clean_string(field.get('title'),4096):return ()
        options=field.get('options')
        if options is None:options=[]
        if not isinstance(options,list) or len(options)>12 or not all(clean_string(x,1200) for x in options):return ()
        result.append(Question(field['title'],tuple(options)))
    return tuple(result)

def user_text(item):
    if item.get('type') not in ('userMessage','steeringUserMessage'):return ''
    parts=item.get('content')
    if not isinstance(parts,list) or len(parts)!=1:return ''
    p=parts[0]
    if not isinstance(p,dict) or p.get('type') not in ('text','input_text'):return ''
    text=p.get('text')
    return text.strip() if isinstance(text,str) else ''

def parse_replies(item):
    text=user_text(item)
    if not text or len(text)>98000:return ()
    if text.startswith('# Context from my IDE setup:\n'):
        text=text.rpartition('\n## My request for Codex:\n')[2].strip()
    if not (text.startswith(OPEN) and text.endswith(CLOSE)):return ()
    try:
        batch=json.loads(text[len(OPEN):-len(CLOSE)])
        if isinstance(batch,dict):batch=[batch]
        if not isinstance(batch,list) or not 1<=len(batch)<=MAX_QUESTIONS:return ()
        results=[];seen=set()
        for row in batch:
            if not isinstance(row,dict) or not clean_string(row.get('questionItemId'),512):return ()
            ident=json.loads(row['questionItemId'])
            if not isinstance(ident,list) or len(ident)!=3:return ()
            tag,call,i=ident
            if (tag!=TAG or not clean_string(call,380) or type(i) is not int or not 0<=i<MAX_QUESTIONS
                or (call,i) in seen or not clean_string(row.get('question'),4096)
                or not clean_string(row.get('answer'),16000)):return ()
            seen.add((call,i));results.append((call,i,row['question'],row['answer']))
        return tuple(results)
    except (ValueError,TypeError,KeyError,RecursionError):return ()

def render_reply(call,questions,answers):
    """The desktop envelope uses JSON-string item IDs. Answers are always supplied by the user."""
    def field(s):
        return compact(s).replace('@',r'\u0040').replace('$',r'\u0024')
    rows=[]
    for i,value in sorted(answers.items()):
        if type(i) is not int or not 0<=i<len(questions) or not clean_string(value,MAX_REPLY):
            raise ValueError('invalid answer')
        key=question_key(call,i)
        if len(key.encode('utf8'))>512:raise ValueError('invalid key')
        rows.append('{"answer":'+compact(value)+',"question":'+field(model_question(questions[i].title))
                    +',"questionItemId":'+field(key)+'}')
    if not rows:raise ValueError('empty answers')
    return OPEN+'\n['+','.join(rows)+']\n'+CLOSE
