import json
import sqlite3
import unittest

from codex_widget import fields
from codex_threads import ThreadRow, unanswered_question
import thread_layout as layout


class AsyncAttentionTest(unittest.TestCase):
    def test_question_slots_resolve_by_thread_and_id(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.execute("CREATE TABLE thread_items(thread_id,turn_id,item_type,item_id,item_json,rollout_ordinal)")
        def item(thread, kind, key, value, ordinal):
            db.execute("INSERT INTO thread_items VALUES(?,?,?,?,?,?)",
                       (thread,"turn",kind,key,json.dumps(value),ordinal))
        def reply(thread, key, index, ordinal):
            ref = json.dumps(["request_user_input_async",key,index])
            body = json.dumps([{"questionItemId":ref}])
            item(thread,"userMessage","response",{"content":[{"text":
                 f"<send_user_message_question_reply>\n{body}\n</send_user_message_question_reply>"}]},ordinal)
        item("a","agentMessage","q",{"delivery":"async","questions":[{},{}]},1)
        reply("b","q",1,2)
        reply("a","other",1,3)
        reply("a","q",0,4)
        self.assertTrue(unanswered_question(db,"a","turn"))
        reply("a","q",1,5)
        self.assertFalse(unanswered_question(db,"a","turn"))

    def test_attention_visible_from_another_page(self):
        rows = [ThreadRow(str(i),"Example "+str(i),"Done") for i in range(6)]
        rows[0] = ThreadRow("0","Open question","Awaiting input")
        self.assertIn(b"1 needs attention", fields(rows,1)[1][layout.FOOTER])
        self.assertNotIn(b"attention", fields(rows,1,False)[1][layout.FOOTER])
