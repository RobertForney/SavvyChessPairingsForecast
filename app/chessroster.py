"""Parse public ChessRoster server-rendered reports without executing JavaScript."""
from __future__ import annotations
import json
import re
from urllib.parse import parse_qs, urlsplit
from .importers import ImportError, normalize_tournament

MAX_BYTES = 8 * 1024 * 1024
_DAY = re.compile(r"^(.*?)\s+\d+\s*-?\s*Day$", re.I)
_RESULTS = {"1":"W","0":"L","½":"D","0.5":"D","1/2":"D","=":"D","W":"W","L":"L","D":"D","H":"HBYE","B":"BYE","U":"ZERO","X":"FORFEIT_WIN","F":"FORFEIT_LOSS","":"UNPLAYED","?":"UNPLAYED","UNPLAYED":"UNPLAYED"}

def is_chessroster_url(url):
    p=urlsplit(str(url or ""))
    return p.scheme=="https" and p.hostname in {"chessroster.com","www.chessroster.com"} and bool(re.fullmatch(r"/tournaments/[^/]+/reports/?",p.path))

def _name(value):
    return " ".join(str(value or "").casefold().split())

def extract_public_data(data):
    if not isinstance(data,bytes) or len(data)>MAX_BYTES:
        raise ImportError("Provide a ChessRoster public reports page of at most 8 MB.")
    text=data.decode("utf-8-sig",errors="replace")
    decoder,chunks=json.JSONDecoder(),[]
    for m in re.finditer(r"self\.__next_f\.push\(\s*",text):
        try: value,_=decoder.raw_decode(text,m.end())
        except ValueError: continue
        if isinstance(value,list) and len(value)>1 and value[0]==1 and isinstance(value[1],str):
            chunks.append(value[1])
    stream="".join(chunks)
    candidates=[]
    for m in re.finditer(r'"initialData"\s*:\s*',stream):
        try: value,_=decoder.raw_decode(stream,m.end())
        except ValueError: continue
        if isinstance(value,dict) and value.get("tournamentId") and isinstance(value.get("sections"),list):
            candidates.append(value)
    if len(candidates)!=1:
        raise ImportError("This page has no single supported ChessRoster public reports payload. Open its public reports page or import an export.")
    return candidates[0]

def available_sections(data):
    p=extract_public_data(data)
    return [{"id":str(s.get("sectionIndex",i)),"name":str(s.get("sectionName",""))} for i,s in enumerate(p["sections"]) if isinstance(s,dict)]

def _rows(section,key):
    value=section.get(key,[])
    if not isinstance(value,list) or any(not isinstance(row,dict) for row in value):
        raise ImportError(f"ChessRoster {key} must contain report rows.")
    return value

def _select(payload,selector,mode,round_filter):
    sections=payload["sections"]
    if not sections or any(not isinstance(s,dict) for s in sections):
        raise ImportError("ChessRoster publishes no usable sections.")
    if selector is not None and str(selector).strip():
        exact=[s for i,s in enumerate(sections) if str(selector)==str(s.get("sectionIndex",i)) or _name(selector)==_name(s.get("sectionName"))]
        if len(exact)==1: return exact,None
    elif len(sections)==1:
        return sections,None
    groups={}
    for s in sections:
        if m:=_DAY.fullmatch(str(s.get("sectionName",""))):
            groups.setdefault(_name(m.group(1)),[]).append(s)
    candidates=[v for k,v in groups.items() if len(v)>1 and (selector is None or _name(selector)==k)]
    if (mode=="registration" or mode=="pairings" and round_filter==1) and len(candidates)==1:
        leaves=candidates[0]
        ids=[str(r.get("playerId") or _name(r.get("name"))) for s in leaves for r in _rows(s,"registrations")]
        if not ids or not all(ids) or len(set(ids))!=len(ids):
            raise ImportError("ChessRoster schedule rosters overlap. Choose one explicit section.")
        return leaves,_DAY.fullmatch(str(leaves[0]["sectionName"])).group(1)
    choices="; ".join(f"{s.get('sectionIndex',i)}: {s.get('sectionName','unnamed')}" for i,s in enumerate(sections))
    raise ImportError("Choose one ChessRoster section. Available sections: "+choices)

def _rating(value):
    s=str(value if value is not None else "").strip()
    if s.casefold() in {"","unr.","unr","unrated","ur","-","----"}: return 0
    if not s.isdecimal() or not 0<=int(s)<=4000:
        raise ImportError(f"Unrecognized ChessRoster rating {s!r}; review assigned pairing ratings.")
    return int(s)

def _byes(value):
    if value is None: return []
    if not isinstance(value,str): raise ImportError("ChessRoster requested byes have an unsupported format.")
    value=value.strip()
    if not value or value.casefold()=="none": return []
    # New public reports spell out requests; older captures use 1,3z.
    # Normalize only an explicit whole-field label, then retain the same
    # round-range and duplicate checks for both publisher representations.
    described=re.fullmatch(r"(Half|Zero)-point:\s*rounds?\s+(\d{1,2}(?:\s*,\s*\d{1,2})*)",value,re.I)
    if described:
        suffix="z" if described.group(1).casefold()=="zero" else ""
        value=",".join(token.strip()+suffix for token in described.group(2).split(","))
    result,used=[],set()
    for token in value.split(","):
        m=re.fullmatch(r"\s*(\d{1,2})([zZ]?)\s*",token)
        if not m or not 1<=int(m.group(1))<=50 or int(m.group(1)) in used:
            raise ImportError(f"Unsupported or duplicate ChessRoster requested-bye round {token!r}.")
        used.add(int(m.group(1)))
        result.append({"round":int(m.group(1)),"points":0 if m.group(2) else .5})
    return result

def _player(row,section):
    name=str(row.get("name") or "").strip()
    if not name: raise ImportError("A ChessRoster player has no name.")
    member=str(row.get("playerId") or "").strip()
    link=urlsplit(str(row.get("uscfLink") or ""))
    match=re.fullmatch(r"/player/(\d{7,9})/?",link.path) if link.hostname=="ratings.uschess.org" else None
    uscf=match.group(1) if match else None
    if uscf and member and uscf!=member: raise ImportError("ChessRoster membership link and player ID disagree.")
    source_id=str(row.get("id") or "").strip()
    identifier=uscf or ("cr:"+member if member else f"cr:{section.get('sectionIndex',0)}:{source_id}" if source_id else "")
    if not identifier: raise ImportError("A ChessRoster player has no public identity.")
    p={"id":identifier,"name":name,"rating":_rating(row.get("rating")),"results":[],"sourceId":source_id or member}
    if uscf: p["usChessId"]=uscf
    if row.get("byes"): p["scheduledByes"]=_byes(row["byes"])
    fide=str(row.get("fideId") or "").strip()
    if fide:
        if not fide.isdecimal(): raise ImportError("A ChessRoster FIDE ID is not numeric.")
        p["fideId"]=fide
    return p

def _result_token(value):
    return str("" if value is None else value).strip().upper()

def _record(token,rnd,numbers):
    value=_result_token(token.get("result"))
    if value not in _RESULTS: raise ImportError(f"Unsupported ChessRoster result {value!r}.")
    result=_RESULTS[value]
    source_opp=str(token.get("opponent") or "").strip()
    opponent=numbers.get(source_opp)
    if source_opp and not opponent and source_opp.upper() not in {"BYE","U","0"}:
        raise ImportError("ChessRoster references an unknown source opponent or pairing number.")
    if result=="UNPLAYED" and not opponent: return None
    if result in {"W","L","D","FORFEIT_WIN","FORFEIT_LOSS"} and not opponent:
        raise ImportError("A ChessRoster game result has no identifiable opponent.")
    color=str(token.get("color") or "").upper()
    if color not in {"","-","W","B"}: raise ImportError("A ChessRoster color is unsupported.")
    return {"round":rnd,"opponentId":opponent,"color":color if color in {"W","B"} and result in {"W","L","D","UNPLAYED"} else None,"result":result,"played":result in {"W","L","D"}}

def _history(section,mode,cutoff):
    registrations=_rows(section,"registrations")
    wall=_rows(section,"wallChart")
    rows=wall or (_rows(section,"standings") if mode=="standings" else registrations) or registrations or _rows(section,"standings")
    players=[_player(row,section) for row in rows]
    by_id={p["id"]:p for p in players}
    registered={str(r.get("playerId")):r for r in registrations if r.get("playerId")}
    numbers={}
    for row,p in zip(rows,players):
        if (reg:=registered.get(str(row.get("playerId")))) and reg.get("byes"):
            p["scheduledByes"]=_byes(reg["byes"])
        if row.get("pairNum") is not None:
            key=str(row["pairNum"])
            if not key.isdecimal() or int(key)<1 or key in numbers: raise ImportError("ChessRoster source pairing numbers must be positive and unique.")
            numbers[key]=p["id"]
            p["sourcePairingNumber"]=int(key)
        if cutoff is None and row.get("score") is not None:
            try: p["reportedScore"]=float(row["score"])
            except (TypeError,ValueError) as e: raise ImportError("ChessRoster published points are not numeric.") from e
    for row,p in zip(rows,players):
        rounds=row.get("rounds",[])
        if not isinstance(rounds,list): raise ImportError("ChessRoster wall-chart rounds must be an array.")
        for rnd,token in enumerate(rounds,1):
            if cutoff is not None and rnd>cutoff: break
            if isinstance(token,dict) and (record:=_record(token,rnd,numbers)):
                p["results"].append(record)
    if mode=="pairings":
        names={}
        for p in players: names.setdefault(_name(p["name"]),[]).append(p["id"])
        for board in _rows(section,"pairings") or _rows(section,"currentPairings"):
            rnd=board.get("round")
            if isinstance(rnd,bool) or not isinstance(rnd,int) or not 1<=rnd<=50: raise ImportError("A ChessRoster pairing has an invalid round.")
            if cutoff is not None and rnd>cutoff: continue
            sides=[]
            for side in ("white","black"):
                key=str(board.get(side+"PairNum") or "")
                identifier=numbers.get(key)
                if not identifier and key and len(names.get(_name(board.get(side+"Name")),[]))==1:
                    identifier=names[_name(board[side+"Name"])][0]
                    numbers[key]=identifier
                sides.append(identifier)
            white,black=sides
            if not white: raise ImportError("A ChessRoster pairing cannot be matched to public player identities.")
            if board.get("isBye"):
                m=re.match(r"([BHUXF])(?:\s|$)",str(board.get("blackName") or "").strip(),re.I)
                if not m: raise ImportError("A ChessRoster bye has no explicit result code; import the wall chart or review it.")
                expected=_RESULTS[m.group(1).upper()]
                existing=next((r for r in by_id[white]["results"] if r["round"]==rnd),None)
                if black: raise ImportError("A ChessRoster bye row also names a board opponent.")
                if existing:
                    # The publisher formats X/F forfeits as bye-style rows even
                    # when the wall chart identifies their nonplayed opponent.
                    forfeit=expected in {"FORFEIT_WIN","FORFEIT_LOSS"}
                    if existing["result"]!=expected or (bool(existing.get("opponentId")) != forfeit):
                        raise ImportError("ChessRoster board bye and wall-chart result/opponent disagree.")
                    existing["color"]=None
                    continue
                if expected in {"FORFEIT_WIN","FORFEIT_LOSS"}:
                    raise ImportError("ChessRoster forfeit row needs its wall-chart opponent identity.")
                by_id[white]["results"].append(_record({"result":m.group(1)},rnd,numbers))
                continue
            if not black or white==black: raise ImportError("A ChessRoster board has unknown or duplicate opponents.")
            for identifier,opponent,side,color in ((white,black,"white","W"),(black,white,"black","B")):
                existing=next((r for r in by_id[identifier]["results"] if r["round"]==rnd),None)
                token=_result_token(board.get(side+"Result"))
                if not token and str(board.get("result") or "").strip() in {"1-0","0-1","1/2-1/2"}:
                    token={"1-0":("W","L"),"0-1":("L","W"),"1/2-1/2":("D","D")}[board["result"]][0 if side=="white" else 1]
                result=_RESULTS.get(token)
                if result not in {"W","D","L","UNPLAYED","FORFEIT_WIN","FORFEIT_LOSS"}: raise ImportError("A ChessRoster board result is unsupported.")
                if existing:
                    if existing["opponentId"]!=opponent: raise ImportError("ChessRoster board and wall-chart opponents disagree.")
                    if result!="UNPLAYED" and existing["result"] not in {"UNPLAYED",result}: raise ImportError("ChessRoster board and wall-chart results disagree.")
                    if existing["result"] in {"W","D","L","UNPLAYED"} and existing.get("color") and existing["color"]!=color:
                        raise ImportError("ChessRoster board and wall-chart colors disagree.")
                    if existing["result"]=="UNPLAYED" and result!="UNPLAYED":
                        existing.update(result=result,played=result in {"W","D","L"})
                    if existing["result"] in {"W","D","L","UNPLAYED"}:
                        if not existing.get("color"): existing["color"]=color
                    else:
                        existing["color"]=None
                    continue
                by_id[identifier]["results"].append({"round":rnd,"opponentId":opponent,"color":color if result in {"W","D","L","UNPLAYED"} else None,"result":result,"played":result in {"W","D","L"}})
    return players

def parse_chessroster(data,filename="reports.html",section=None,source_url=None,report_type=None,round_filter=None):
    payload=extract_public_data(data)
    if source_url and is_chessroster_url(source_url):
        requested_id=urlsplit(source_url).path.strip("/").split("/")[1]
        if requested_id!=str(payload.get("tournamentId")):
            raise ImportError("ChessRoster payload belongs to a different tournament than the requested URL.")
    query=parse_qs(urlsplit(source_url or "").query)
    mode=str(report_type or "auto").casefold()
    if mode=="auto": mode=str(query.get("reportType",["standings"])[0]).casefold()
    mode={"registrations":"registration","wallchart":"standings","current-pairings":"pairings","currentpairings":"pairings"}.get(mode,mode)
    if mode not in {"registration","pairings","standings"}: raise ImportError("Choose ChessRoster registration, pairings or standings mode.")
    if section is not None and not str(section).strip(): section=None
    if section is None and query.get("section"): section=query["section"][0]
    if round_filter is None and query.get("round"):
        value=query["round"][0]
        if not value.isdecimal(): raise ImportError("The ChessRoster round filter must be a whole number.")
        round_filter=int(value)
    if round_filter is not None and (isinstance(round_filter,bool) or not isinstance(round_filter,int) or not 1<=round_filter<=50):
        raise ImportError("The ChessRoster round filter must be from 1 through 50.")
    selected,family=_select(payload,section,mode,round_filter)
    players=[]
    for s in selected:
        parsed=[_player(r,s) for r in _rows(s,"registrations")] if mode=="registration" else _history(s,mode,round_filter)
        if not parsed: raise ImportError(f"ChessRoster publishes no {mode} players in the selected section.")
        if family or _DAY.fullmatch(str(s.get("sectionName",""))):
            for p in parsed: p["schedule"]=str(s["sectionName"])
        players.extend(parsed)
    warnings=["ChessRoster source pairing numbers and standings ranks are not confirmed original tournament pairing numbers."]
    if mode=="registration": warnings.append("Registration-only roster: no published opponents, results, standings points or completed-round counters were imported.")
    unrated=sum(p["rating"]==0 for p in players)
    if unrated: warnings.append(f"{unrated} players have no published numeric rating; confirm any assigned pairing ratings.")
    feed={"provider":"chessroster","reportType":mode,"identityScope":"public-player-identities","roundsKnown":False,"availableSections":[{"id":str(s.get("sectionIndex",i)),"name":str(s.get("sectionName",""))} for i,s in enumerate(payload["sections"])],"historyColumns":sorted({r["round"] for p in players for r in p["results"]})}
    if any(p.get("usChessId") for p in players): feed["assumedSetup"]={"profile":"us-chess"}
    settings={}
    if family:
        settings={"schedulePolicy":"separate","schedulePolicyUntilRound":1,"registrationPoolAssumption":True}
        feed["poolPolicyScope"]={"throughRound":1,"unconfirmedMerge":True}
        feed.setdefault("assumedSetup",{})["schedulePolicy"]="separate"
        warnings.append("Sibling schedules are assumed separate for round 1 only. Confirm the later merge/pool policy before another round.")
    if round_filter is not None: feed["roundFilter"]=round_filter
    return normalize_tournament({"name":str(payload.get("tournamentName") or "ChessRoster tournament"),"section":family or str(selected[0].get("sectionName") or "Open"),"rounds":50,"players":players,"warnings":warnings,"feed":feed,"sourceSettings":settings,"provenance":{"source":source_url or filename,"provider":"ChessRoster public reports","reportType":mode,"reportVersion":payload.get("reportVersion")}},filename,"ChessRoster public "+mode)

