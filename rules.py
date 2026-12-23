"""Generate deployment rules locally. Never commit a generated file with real identity data."""
import json
import sys
from domain import email

def rules(owner):
    owner=email(owner)
    who="auth.token.email.toLowerCase()"
    admin=who+" === '"+owner+"'"
    authorized=("auth != null && auth.token.email_verified === true && ("+admin+
                " || root.child('yu/access').child("+who+".replace('.', ',')).val() === true)")
    head="root.child('yu/head/seq')"
    next_seq="(("+head+".exists() && newData.child('seq').val() === "+head+".val() + 1) || (!"+head+".exists() && newData.child('seq').val() === 1 && "+admin+"))"
    item="newData.parent().child('events').child(newData.child('key').val())"
    newhead="newData.parent().parent().child('head')"
    operation="newData.child('op').val()"
    return {"rules":{"yu":{
      "head":{
        ".read":authorized,
        ".write":authorized+" && newData.exists() && "+next_seq,
        ".validate":"newData.hasChildren(['key','seq']) && newData.child('key').isString() && "+item+".child('seq').val() === newData.child('seq').val()",
        "key":{".validate":"newData.isString() && newData.val().matches(/^e[0-9a-f]{32}$/)"},
        "seq":{".validate":"newData.isNumber()"},"$other":{".validate":False}},
      "events":{
        ".read":authorized,".indexOn":["seq"],
        "$id":{
          ".write":authorized+" && !data.exists() && newData.exists() && "+next_seq+" && "+newhead+".child('key').val() === $id && "+newhead+".child('seq').val() === newData.child('seq').val()",
          ".validate":"newData.hasChildren(['actor','op','seq','at','payload']) && newData.child('actor').val() === "+who+" && ((!"+head+".exists() && "+operation+" === 'init' && "+admin+") || ("+head+".exists() && ("+operation+".matches(/^(newProject|new|ack|begin|change|toggle|submit|feedback|finish)$/) || (("+operation+" === 'member' || "+operation+" === 'status') && "+admin+"))))",
          "at":{".validate":"newData.isNumber() && newData.val() === now"},
          "payload":{".validate":"newData.isString() && newData.val().length <= 24000"},
          "op":{".validate":"newData.isString()"},
          "actor":{".validate":"newData.isString()"},
          "seq":{".validate":"newData.isNumber()"},
          "$other":{".validate":False}}},
      "access":{"$email":{
        ".write":"auth != null && auth.token.email_verified === true && "+admin,
        ".validate":"newData.isBoolean()"}}
    }}}

if __name__ == '__main__':
    print(json.dumps(rules(sys.argv[1]),indent=2))

