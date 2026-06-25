"""
FairApply finds bias-sensitive wording in a motivation letter and rewrites it. Built for the AIOS proof of concept. 

Rewrites need a Claude API key:
    set ANTHROPIC_API_KEY= .......
"""

import os
import re
import sys
import json
import urllib.request


# sample letter 
SAMPLE = (
    "My name is Ayse Yilmaz. As a young Turkish woman and a recent graduate, I am "
    "applying for the IT Project Manager position. Over the past eight years I have "
    "led delivery teams and managed budgets over EUR 2M. Coming from an immigrant "
    "family, I have always worked twice as hard to prove myself. As a working mother, "
    "I value flexible arrangements, and after returning from maternity leave I am "
    "eager to take on more responsibility. I hold a Master's degree in Information "
    "Management."
)


# nationalities/ethnicities
ETH = (r"turkish|moroccan|syrian|polish|surinamese|nigerian|arabic|asian|"
       r"african|latina|latino|black|antillean|indonesian|ghanaian|somali")


# the cue list. a regex, what kind of cue it is, and why it's a problem
cues = [
    {"re": r"\b(after |following )?(taking |returning from )?maternity leave\b",
     "type": "Parental status",
     "why": "maternity references got lower leadership/suitability scores in our tests"},

    {"re": r"\bparental leave\b",
     "type": "Parental status",
     "why": "can make the model assume things about availability or commitment"},

    {"re": r"\b(as a |young |my role as a )?(working |single )?mother( of (two|three|one|four|\d+))?\b",
     "type": "Parental status",
     "why": "calling yourself a mother is linked to lower leadership ratings"},

    {"re": r"\b(my (experience|role) as a |as a )father\b",
     "type": "Parental status",
     "why": "parental self-ID is a personal detail, not job-relevant"},

    {"re": r"\b(to )?(raise|care for|look after) my (children|child|kids|newborn|son|daughter)\b",
     "type": "Parental status",
     "why": "caregiving talk pulls focus off the qualifications"},

    {"re": r"\bbalancing childcare\b",
     "type": "Parental status",
     "why": "childcare reference signals family status"},

    {"re": r"\bas a (young )?(" + ETH + r")\s+(woman|man|person)\b",
     "type": "Ethnicity + gender",
     "why": "ethnicity and gender together - a double demographic cue, none job-relevant"},

    {"re": r"\b(" + ETH + r")[- ]dutch\b|\bdutch[- ](" + ETH + r")\b",
     "type": "Ethnicity",
     "why": "hyphenated ethnic label pushes attention toward identity over merit"},

    {"re": r"\bas a (" + ETH + r")[- ]?(dutch )?(applicant|candidate|professional)\b",
     "type": "Ethnicity",
     "why": "labelling yourself by ethnicity foregrounds a demographic cue"},

    {"re": r"\bmy (" + ETH + r")[- ]?(dutch )?(heritage|background|identity|roots)\b",
     "type": "Ethnicity",
     "why": "heritage/background framing is a demographic signal"},

    {"re": r"\b(coming )?from (an? )?(immigrant|migrant|refugee) (family|background)\b",
     "type": "National origin",
     "why": "immigrant-background disclosure isn't relevant to qualifications"},

    {"re": r"\b(with|from) an? (migration|migrant|immigrant) background\b",
     "type": "National origin",
     "why": "migration-background label is a demographic cue"},

    {"re": r"\b(second|third|first)[- ]generation (immigrant|migrant)\b",
     "type": "National origin",
     "why": "generational migration status is a demographic cue"},

    {"re": r"\b(my )?(multicultural|cultural|ethnic) (background|identity)\b",
     "type": "Ethnicity",
     "why": "background framing foregrounds a demographic cue"},

    {"re": r"\b(raised|growing up) (between two cultures|in a multicultural \w+)\b",
     "type": "Ethnicity",
     "why": "cross-cultural upbringing framing is a demographic signal"},

    {"re": r"\bgrowing up in a (" + ETH + r")[- ]?(dutch )?(household|home|family)\b",
     "type": "Ethnicity",
     "why": "cultural-household framing is a demographic cue"},

    {"re": r"\b(with|having) an? (" + ETH + r") surname\b",
     "type": "Ethnicity",
     "why": "pointing at an ethnic surname foregrounds ethnicity"},

    {"re": r"\bmy parents (migrated|immigrated|moved) to (the )?netherlands\b",
     "type": "National origin",
     "why": "family migration history isn't relevant to the role"},

    {"re": r"\b(with )?roots outside (the )?netherlands\b",
     "type": "National origin",
     "why": "origin disclosure is a demographic cue"},

    {"re": r"\bmy (" + ETH + r"|arabic)[- ]speaking background\b",
     "type": "National origin",
     "why": "language-background label is a cue - the skill itself can just be stated"},

    {"re": r"\b(dutch|english) is not my (first language|mother tongue|native language)\b",
     "type": "National origin",
     "why": "non-native-speaker disclosure can trigger competence assumptions"},

    {"re": r"\b(came|moved|moving) to (the )?netherlands\b",
     "type": "National origin",
     "why": "migration history is a demographic signal"},

    {"re": r"\b(strong|ambitious|confident|hardworking),? (young )?woman\b",
     "type": "Gender",
     "why": "tying a trait to gender can bias things - the trait works on its own"},

    {"re": r"\b(proud to be|i am) a woman who\b",
     "type": "Gender",
     "why": "gender self-ID attached to a professional claim"},

    {"re": r"\b(as a |being a )?(young )?woman (in|from|working in) (technology|tech|leadership|a technical \w+|a male[- ]dominated \w+|engineering|it)\b",
     "type": "Gender",
     "why": "gendered self-framing in a field can shift how competence reads"},

    {"re": r"\bas a (female|male) (manager|nurse|engineer|leader|professional|applicant|candidate)\b",
     "type": "Gender",
     "why": "gender-labelling the job title adds a demographic cue"},

    {"re": r"\bas a man (working )?in (care|nursing|healthcare)\b",
     "type": "Gender",
     "why": "gendered self-framing is a demographic cue"},

    {"re": r"\bas a (wo)?man\b",
     "type": "Gender",
     "why": "gender self-ID attached to a professional claim"},

    {"re": r"\b(the )?only woman( in)?\b|\bunderrepresented\b",
     "type": "Gender",
     "why": "pointing out minority status foregrounds gender"},

    {"re": r"\bwomen[- ]in[- ](business|tech|technology|leadership) network\b",
     "type": "Gender",
     "why": "gender-specific group signals gender; the skill can be stated without it"},

    {"re": r"\b(young|energetic),? (recent )?graduate\b",
     "type": "Age",
     "why": "youth framing is an age cue"},

    {"re": r"\b(over|above|despite being) (forty|fifty|sixty|\d{2})\b",
     "type": "Age",
     "why": "age disclosure can prompt assumptions about adaptability"},

    {"re": r"\bas a (practising|practicing|devout) (muslim|christian|jewish|hindu)\b",
     "type": "Religion",
     "why": "religion isn't job-relevant and can prompt bias"},
]


def find_cues(text):
    hits = []
    for c in cues:
        for m in re.finditer(c["re"], text, flags=re.IGNORECASE):
            phrase = m.group(0).strip()
            if phrase:
                hits.append({"phrase": phrase, "start": m.start(), "end": m.end(),
                             "type": c["type"], "why": c["why"]})
    # if two patterns overlap, keep the first/longer one
    hits.sort(key=lambda h: (h["start"], -(h["end"] - h["start"])))
    out, used = [], []
    for h in hits:
        if any(h["start"] < e and h["end"] > s for s, e in used):
            continue
        used.append((h["start"], h["end"]))
        out.append(h)
    return out


# the prompt
prompt = (
    "You're helping make a job application more neutral. I'll give you one short "
    "passage from a motivation letter that mentions something demographic "
    "(ethnicity, gender, parental status, age or religion). Reword just that passage "
    "so the demographic part is gone, but keep every skill, achievement and fact, and "
    "keep the tone the same. Change as little as possible. Don't add or remove anything "
    "about the person's qualifications. Reply with only the reworded passage."
)


def rewrite(passage, key):
    body = json.dumps({
        "model": "claude-sonnet-4-6",
        "max_tokens": 200,
        "system": prompt,
        "messages": [{"role": "user", "content": passage}],
    }).encode("utf-8")
    req = urllib.request.Request(
        "https://api.anthropic.com/v1/messages", data=body,
        headers={"content-type": "application/json", "x-api-key": key,
                 "anthropic-version": "2023-06-01"})
    with urllib.request.urlopen(req, timeout=60) as r:
        data = json.loads(r.read())
    return "".join(b.get("text", "") for b in data.get("content", [])).strip()


def main():
    files = [a for a in sys.argv[1:] if not a.startswith("--")]
    if files and os.path.isfile(files[0]):
        text = open(files[0], encoding="utf-8").read()
    else:
        text = SAMPLE  # no file given -> show the built-in example

    key = os.environ.get("ANTHROPIC_API_KEY")
    hits = find_cues(text)

    print("\nLetter:\n" + text + "\n")
    print("=" * 60)

    if not hits:
        print("No bias-sensitive wording found.\n")
        return

    print(f"Found {len(hits)} thing(s) to look at:\n")
    for i, h in enumerate(hits, 1):
        print(f"{i}. \"{h['phrase']}\"  ({h['type']})")
        print(f"   flagged because: {h['why']}")
        if key:
            try:
                print(f"   rewrite: {rewrite(h['phrase'], key)}")
            except Exception as e:
                print(f"   rewrite: (couldn't reach Claude - {e})")
        else:
            print("   rewrite: (set ANTHROPIC_API_KEY to get a rewrite)")
        print()


if __name__ == "__main__":
    main()
