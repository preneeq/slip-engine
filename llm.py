"""LLM news layer. It may nudge expected goals by a clamped multiplier from injury/lineup news.
It never picks bets and never touches probabilities directly."""
import os, json
from config import SETTINGS as S

def adjust(home, away, xg, injuries, extra_news=""):
    if not injuries and not extra_news or not os.environ.get("ANTHROPIC_API_KEY"):
        return (1.0, 1.0), ""
    import anthropic
    c = anthropic.Anthropic()
    prompt = (f"Match: {home} v {away}. Model expected goals: {xg[0]:.2f} - {xg[1]:.2f}.\n"
              f"Injuries/suspensions:\n" + "\n".join(injuries[:20]) + f"\n{extra_news}\n"
              'Return ONLY JSON: {"home_mult": float, "away_mult": float, "note": "<=25 words"}. '
              "Multipliers scale each side's expected goals (1.0 = no change). Adjust only for confirmed absences of key "
              "attackers/goalkeepers/defenders; stay between 0.85 and 1.15; default to 1.0 when unsure.")
    try:
        r = c.messages.create(model="claude-sonnet-5-5", max_tokens=200, messages=[{"role": "user", "content": prompt}])
        d = json.loads(r.content[0].text.strip().strip("`").removeprefix("json").strip())
        lo, hi = S["llm_clamp"]
        return (min(hi, max(lo, float(d["home_mult"]))), min(hi, max(lo, float(d["away_mult"])))), str(d.get("note", ""))
    except Exception:
        return (1.0, 1.0), ""
