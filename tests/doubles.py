"""Explicit deterministic test doubles. Never imported by the Streamlit app."""
import re

from marketplace.schemas import SemanticUpdate


def empty_semantic_update():
    return {"intents":[],"constraint_updates":[],"price_mentions":[],"listing_reference":{"kind":"none"},
            "channel_consent":{"status":"unchanged","object_scope":"marketplace_chat"},
            "viewing_confirmation":{"status":"unchanged","object_scope":"viewing_proposal"},
            "intermediary_preference":{"status":"unchanged","object_scope":"intermediary"},
            "personal_contact":{"status":"unchanged","object_scope":"personal_contact"},
            "proposal_change":None,"risk_updates":[],"verification_requests":[],"uncertainties":[]}


class DeterministicConversationDouble:
    """Small fixture-oriented interpreter for backend tests, not a production policy."""

    def __init__(self, runtime=None):
        self.runtime = runtime
        self.model="scripted-test-double"
        self.metrics = {"calls": 0, "latency_ms": 0, "prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}

    def extract(self, context):
        self.metrics["calls"] += 1
        message = context["current_message"]
        text = message["text"]
        low = text.casefold()
        role = context["actor"]
        mid = message["message_id"]
        state = context["state"]
        data = empty_semantic_update()

        amounts = re.findall(r"(?<!\w)(\d+(?:[.,]\d+)?)\s*(?:triệu|tr)\b", low)
        values = [round(float(value.replace(',', '.')) * 1_000_000) for value in amounts]
        hard = any(word in low for word in ("tối đa", "không quá", "trần", "nâng ngân sách", "budget cap"))
        budget_context = any(word in low for word in ("ngân sách", "tối đa", "chỉ mua", "không quá", "trần", "nâng ngân sách", "budget", "tầm", "khoảng"))
        if role == "buyer" and values and budget_context:
            field = "buyer_budget_hard_cap_vnd" if hard else "buyer_budget_target_vnd"
            data["constraint_updates"] = [{"field": field, "operation": "set", "value": values[-1], "source_message_id": mid, "evidence_text": text}]
            data["intents"] = ["change_budget"]
        if role == "buyer" and "honda" in low:
            data["constraint_updates"].append({"field":"brands","operation":"set","value":["Honda"],"source_message_id":mid,"evidence_text":text})
        elif role == "buyer" and "yamaha" in low:
            data["constraint_updates"].append({"field":"brands","operation":"set","value":["Yamaha"],"source_message_id":mid,"evidence_text":text})
        if role == "buyer" and any(place in low for place in ("hcm", "sài gòn", "hồ chí minh")):
            data["constraint_updates"].append({"field":"location","operation":"set","value":"HCM","source_message_id":mid,"evidence_text":text})
        if "tìm" in low and role == "buyer": data["intents"].append("search_listings")

        reference = {"kind": "none", "source_message_id": mid, "evidence_text": ""}
        candidates = context.get("available_inventory", [])
        if role in {"buyer", "seller"}:
            if re.search(r"không\s+(?:chọn|lấy)", low):
                reference = {"kind": "rejected", "source_message_id": mid, "evidence_text": text}
                data["intents"].append("select_listing")
            else:
                matches = [item for item in candidates if item.get("model", "").casefold() in low]
                year_match = re.search(r"20\d{2}", low)
                if year_match: matches = [item for item in matches if item.get("year") == int(year_match.group())]
                if not year_match and values and len(matches)>1:
                    priced=[item for item in matches if item.get("price_vnd") in values]
                    if len(priced)==1: matches=priced
                ordinal_match = re.search(r"(?:thứ\s+(?:hai|2)|chiếc thứ hai)", low)
                if not ordinal_match: ordinal_match=re.search(r"(?:chiếc|con|xe)\s+(?:đầu tiên|đầu|thứ nhất|thứ 1)",low)
                if matches or ordinal_match:
                    ordinal = 2 if ordinal_match and any(x in ordinal_match.group() for x in ("hai","2")) else (1 if ordinal_match else None)
                    kind = "model_year" if matches and year_match else ("model" if matches else "ordinal")
                    reference = {"kind": kind, "source_message_id": mid, "evidence_text": text,
                                 "model_signal": matches[0]["model"] if matches else None,
                                 "year_signal": int(year_match.group()) if year_match else None,
                                 "ordinal": ordinal,
                                 "listing_id": matches[0]["listing_id"] if matches else None}
                    if role=="buyer" and any(word in low for word in ("chọn", "lấy", "đổi sang")):
                        data["intents"].append("select_listing")
                    elif role=="buyer" and not state.get("active_listing"):
                        data["intents"].append("listing_detail")
                elif role=="buyer" and values and "xe" in low:
                    reference={"kind":"ambiguous","source_message_id":mid,"evidence_text":text}
                    data["uncertainties"]=[{"question":"Bạn đang nhắc đến listing nào?","object_scope":"listing_reference","source_message_id":mid,"evidence_text":text}]
        elif role=="buyer" and values and any(word in low for word in ("xe", "con xe")):
            reference={"kind":"ambiguous","source_message_id":mid,"evidence_text":text}
            data["uncertainties"]=[{"question":"Bạn đang nhắc đến listing nào?","object_scope":"listing_reference","source_message_id":mid,"evidence_text":text}]
        data["listing_reference"] = reference
        if values and not budget_context:
            listing = next((item for item in candidates if item.get("model", "").casefold() in low), None)
            kind = "seller_ask" if role == "seller" else "listing_price"
            data["price_mentions"] = [{"kind": kind, "amount_vnd": values[-1], "listing_id": listing.get("listing_id") if listing else None,
                                       "source_message_id": mid, "evidence_text": text}]

        def status_for(words, negative, deferred, conditional):
            if any(word in low for word in deferred): return "deferred"
            if any(word in low for word in conditional): return "conditional"
            if any(word in low for word in negative): return "negative"
            if any(word in low for word in words): return "affirmative"
            return "unchanged"

        consent_status = status_for(("đồng ý", "chấp nhận", "ok chat", "dùng chat"),
                                    ("không đồng ý", "không mở chat", "không kết nối"),
                                    ("chưa đồng ý", "chưa sẵn sàng"),
                                    ("đồng ý nếu", "nếu người bán"))
        if not any(word in low for word in ("chat", "kênh", "nền tảng", "kết nối")):
            consent_status="unclear" if role=="seller" and any(word in low for word in ("môi giới","trung gian")) else "unchanged"
        if "chat trực tiếp" in low and any(w in low for w in ("cũng được", "thì được")) and consent_status == "unchanged": consent_status = "unclear"
        data["channel_consent"] = {"status": consent_status, "object_scope": "marketplace_chat", "source_message_id": mid if consent_status != "unchanged" else None,
                                   "condition": "cần đủ giấy tờ" if consent_status == "conditional" else None, "evidence_text": text if consent_status != "unchanged" else ""}
        if consent_status != "unchanged": data["intents"] = ["connect"]
        if consent_status == "affirmative" and not any(word in low for word in ("chat", "kênh", "nền tảng")):
            data["channel_consent"]={"status":"unclear","object_scope":"marketplace_chat","source_message_id":mid,"evidence_text":text}
        if role == "seller" and any(word in low for word in ("môi giới", "trung gian")):
            pref_status = "negative" if "không" in low or "đừng" in low else "affirmative"
            data["intermediary_preference"] = {"status": pref_status, "object_scope": "intermediary", "source_message_id": mid, "evidence_text": text}
        if any(word in low for word in ("số điện thoại", "phone")):
            contact_status="negative" if "không chia sẻ" in low or "không gửi" in low else "unchanged"
            if contact_status!="unchanged": data["personal_contact"]={"status":contact_status,"object_scope":"personal_contact","source_message_id":mid,"evidence_text":text}

        proposal = state.get("pending_proposal")
        if proposal:
            confirm_status = status_for(("xác nhận lịch", "đồng ý lịch", "chốt lịch", "đến được"),
                                        ("không xác nhận", "không đồng ý lịch"),
                                        ("chưa xác nhận", "chưa chốt", "hỏi lại người nhà"),
                                        ("đồng ý nếu",))
            if "lịch" in low and confirm_status=="unchanged": confirm_status="unclear"
            proposal_change = None
            hour_match = re.search(r"(\d{1,2})(?::(\d{2}))?\s*(?:giờ|h)", low)
            place_match = re.search(r"địa điểm sang\s+(.+)$", text, re.I)
            if hour_match and any(w in low for w in ("đổi", "chuyển", "nhưng đổi")):
                current_time = proposal["time"]
                hour, minute = int(hour_match.group(1)), int(hour_match.group(2) or 0)
                proposal_change = {"operation":"change","time": current_time[:11] + f"{hour:02d}:{minute:02d}:00" + current_time[19:], "place": None,
                                  "status": "conditional", "source_message_id": mid, "evidence_text": text}
            if place_match:
                proposal_change = {"operation":"change","time": None, "place": place_match.group(1).strip(), "status": "conditional", "source_message_id": mid, "evidence_text": text}
            data["proposal_change"] = proposal_change
            if proposal_change:
                confirm_status = "unchanged"
            data["viewing_confirmation"] = {"status": confirm_status, "object_scope": "viewing_proposal", "proposal_id": proposal["proposal_id"],
                                             "source_message_id": mid if confirm_status != "unchanged" else None, "evidence_text": text if confirm_status != "unchanged" else ""}
        risk_listing = None
        if "giấy tờ" in low or "hồ sơ" in low or "sang tên" in low:
            mentioned = next((item for item in candidates if item.get("model", "").casefold() in low), None)
            risk_listing = mentioned.get("listing_id") if mentioned else ((state.get("active_listing") or {}).get("listing_id") or context.get('lead_fixture_listing_id'))
            if risk_listing:
                paperwork_status="pending" if any(word in low for word in ("chờ", "đang", "pending", "chưa")) else ("ready" if any(word in low for word in ("đầy đủ","sẵn sàng","rồi","ngay")) else "pending")
                data["risk_updates"] = [{"kind": "paperwork_review", "status": "reported", "paperwork_status":paperwork_status,"listing_id": risk_listing, "source_message_id": mid, "evidence_text": text}]
        return data

    def __call__(self, state):
        message = state["input"]
        role = message["sender"]
        current_id = message["message_id"]
        if state.get("tool_result"):
            result=state["tool_result"].get("result") or {}; name=state["tool_result"].get("tool")
            if state["tool_result"].get("status")=="failed":
                return {"reply":"Mình chưa hoàn tất thao tác. Có thể thử lại sau khi kiểm tra thông tin.","action":"tool_failure","reason":"Tool execution failed","evidence":[current_id]}
            if name=="search_listings": reply=f"Mình tìm thấy {len(result)} lựa chọn phù hợp. Bạn có thể chọn một chiếc để xem chi tiết."
            elif name=="get_listing_detail": reply=f"Đây là thông tin tin {result.get('brand')} {result.get('model')} {result.get('year')}: {result.get('price_vnd')} VND. Tình trạng giấy tờ: {result.get('paperwork','chưa rõ')}."
            elif name=="create_chat_bridge": reply=f"Đã mở chat trực tiếp cho hai bên. Mã kênh: {result.get('channel_id')}"
            elif name=="book_appointment": reply="Lịch xem xe đã được xác nhận." if result.get("status")=="confirmed" else "Mình đã lưu đề xuất xem xe; cần hai bên xác nhận đúng lịch."
            else: reply="Mình đã ghi lại yêu cầu chuyển bộ phận phụ trách xem xét."
            return {"reply":reply,"action":"respond","reason":"Respond to executed tool result","evidence":[current_id]}
        request = None
        constraints = state.get("constraints", {})
        if state.get("pending_proposal") and {p for p,v in state.get("pending_confirmations",{}).items() if v.get("status")=="confirmed"} >= {"buyer", "seller"}:
            p = state["pending_proposal"]
            request = {"name":"book_appointment", "args":{"listing_id":p["listing_id"],"time":p["time"],"place":p["place"]}}
        elif state.get("active_listing") and not state.get("channel_id") and all(state.get("channel_consents",{}).get(p,{}).get("status")=="granted" for p in ("buyer","seller")):
            request = {"name":"create_chat_bridge", "args":{"listing_id":state["active_listing"]["listing_id"]}}
        elif state.get("active_listing") and state["active_listing"].get("source_message_id")==current_id and "select_listing" in state.get("semantic_update",{}).get("intents",[]):
            request = {"name":"get_listing_detail", "args":{"listing_id":state["active_listing"]["listing_id"]}}
        elif role == "buyer" and "search_listings" in state.get("semantic_update",{}).get("intents",[]):
            budget=constraints.get("buyer_budget_vnd") or constraints.get("buyer_budget_target_vnd")
            args={"brand":constraints.get("brands",[]),"location":constraints.get("location")}
            if budget: args["price_range"]=[0,budget]
            if constraints.get("min_year"): args["year_range"]=[constraints["min_year"],2100]
            request={"name":"search_listings","args":args}
        elif "đề xuất lịch" in message["text"].casefold() and state.get("channel_id"):
            listing=state.get("active_listing") or {}
            request={"name":"book_appointment","args":{"listing_id":listing["listing_id"],"time":"2026-12-05T10:00:00+07:00","place":"Quán cà phê A"}}
        if request:
            return {"reply":"Đang thực hiện bước tiếp theo.","action":request["name"],"args":request["args"],"reason":"Scripted fixture decision","evidence":[current_id]}
        reply="Đã ghi nhận thông tin."
        if state.get("open_questions"): reply=state["open_questions"][0]
        elif state.get("semantic_update",{}).get("channel_consent",{}).get("status") in {"negative","deferred","conditional","unclear"}: reply="Mình chưa tạo chat; cần làm rõ hoặc có đồng ý rõ ràng."
        elif state.get("semantic_update",{}).get("viewing_confirmation",{}).get("status") in {"negative","deferred","conditional","unclear"}: reply="Mình chưa ghi nhận xác nhận lịch."
        return {"reply":reply,"action":"clarify" if state.get("open_questions") else "respond","reason":"Scripted fixture response","evidence":[current_id]}

    def compact_summary(self, previous, messages, state):
        addition=" | ".join(f"{item.get('sender')}: {item.get('text')}" for item in messages)
        return "\n".join(value for value in (previous, addition) if value)[-3000:]
