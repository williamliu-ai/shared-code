"""Prompt text classification and normalization. No log content lives here."""
import re

SYSREM = re.compile(r"<system-reminder>.*?</system-reminder>", re.S)
WRAPPED = re.compile(
    r"^\s*<(command-name|command-message|command-args|local-command-stdout|local-command-stderr|"
    r"task-notification|ide_opened_file|ide_selection|system-reminder|user-prompt-submit-hook|"
    r"bash-input|bash-stdout|bash-stderr|environment_context|user_instructions|codex_internal_context|"
    r"recommended_plugins|permissions|skill|subagent_notification|turn_aborted|user_action|image)",
    re.I,
)
INTERRUPT = re.compile(r"^\s*\[Request interrupted by user", re.I)
COMPACT = re.compile(r"^\s*This session is being continued from a previous conversation", re.I)
AGENT_AUTHORED = re.compile(
    r"^\s*(you are (a|an|the|acting|authoring|reviewing|being|now|codex|opus|claude|fable|gpt)\b|#+ |"
    r"act as (a|an|the)\b|adversarial(ly)? review|read-only .{0,40}review|return exactly:|reply with|"
    r"(claude|codex|opus|fable)[^\n]{0,20}:\s|task:|role:|context:|instructions?:|objective:|\{\s*\")",
    re.I,
)
CORRECTION = re.compile(
    r"\b(no[,.! ]|don'?t|do not|never|always|stop|i told you|i said|i asked|again|not what i|wrong|"
    r"instead|should have|shouldn'?t|why did you|why didn'?t|you didn'?t|you ignored|not that|undo|"
    r"revert|as i said|remember|from now on|make sure|must|rule)\b",
    re.I,
)
RULE_LIKE = re.compile(r"\b(always|never|do not|don'?t|from now on|make sure|remember to|must|rule:|by default)\b", re.I)

TASK_TYPES = [
    ("review", r"\b(review|audit|critique|adversarial|verdict|findings)\b"),
    ("debug", r"\b(bug|fix|broken|fail(s|ed|ing)?|error|crash|doesn.?t work|not work|regression|debug|traceback)\b"),
    ("research", r"\b(research|investigate|compare|benchmark|explore|look into|survey|find out|analy[sz]e|inventory|what is|how does|why does)\b"),
    ("build", r"\b(implement|build|create|add|write|develop|scaffold|refactor|extend|design|spec|plan|milestone|migrate|ship)\b"),
    ("ops", r"\b(deploy|install|run|restart|start|stop|commit|push|merge|release|publish|cron|config|setup|set up|mount|backup|clean ?up)\b"),
    ("content", r"\b(post|linkedin|article|podcast|episode|draft|blog|email|summar(y|ize)|journal|accomplishment)\b"),
]
_TASK_RX = [(name, re.compile(rx, re.I)) for name, rx in TASK_TYPES]

STOPWORDS = set(
    "a an the and or but if then so to of in on at for with by from as is are was were be been being it its this that "
    "these those i you we they he she me my your our their them him her do does did done have has had can could should "
    "would will shall may might must not no yes ok okay please just also very too more most much many some any all each "
    "every both few own same other another such what which who whom whose when where why how here there now than up down "
    "out over under again further once about into through during before after above below between off only".split()
)


def clean(text):
    return SYSREM.sub("", text or "").strip()


def classify_user_text(text):
    """Return a kind label for a user-role text: human, slash_command, hook_wrapped, interrupt, compact_summary, agent_authored, empty."""
    if not isinstance(text, str):
        return "empty"
    t = clean(text)
    if not t:
        return "empty"
    if t.startswith("/") and "\n" not in t[:80]:
        return "slash_command"
    if t.startswith("<command-name>") or t.startswith("<command-message>"):
        return "slash_command"
    if INTERRUPT.match(t):
        return "interrupt"
    if COMPACT.match(t):
        return "compact_summary"
    if WRAPPED.match(t) or t.startswith("<") or t.startswith("# AGENTS.md") or t.startswith("Base directory for this skill"):
        return "hook_wrapped"
    if AGENT_AUTHORED.match(t):
        return "agent_authored"
    return "human"


def is_human_prompt(text):
    return classify_user_text(text) == "human"


def normalize(text):
    t = clean(text).lower()
    t = re.sub(r"https?://\S+", " <url> ", t)
    t = re.sub(r"(/[\w.@~-]+){2,}", " <path> ", t)
    t = re.sub(r"\b[0-9a-f]{7,}\b", " <id> ", t)
    t = re.sub(r"\d+", " <n> ", t)
    t = re.sub(r"`[^`]*`", " <code> ", t)
    t = re.sub(r"[^a-z<>\s]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def _stem(word):
    for suf in ("ing", "ies", "ed", "es", "s"):
        if len(word) > len(suf) + 3 and word.endswith(suf):
            return word[: -len(suf)]
    return word


def keyword_bag(text):
    """Set of stemmed content words; used for the 'keyword' clustering level."""
    return {_stem(w) for w in normalize(text).split() if w not in STOPWORDS and not w.startswith("<") and len(w) > 2}


def shingles(norm_text, n=3):
    words = norm_text.split()
    if len(words) < n:
        return set(words)
    return {" ".join(words[i : i + n]) for i in range(len(words) - n + 1)}


def task_type(text):
    t = clean(text)
    for name, rx in _TASK_RX:
        if rx.search(t):
            return name
    return "other"


def has_correction_marker(text):
    return bool(CORRECTION.search(clean(text)))


def is_rule_like(text):
    return bool(RULE_LIKE.search(clean(text)))


def display_snippet(text, limit=140):
    """Representative text for reports: paths and URLs masked, whitespace collapsed, truncated."""
    t = clean(text)
    t = re.sub(r"https?://\S+", "<url>", t)
    t = re.sub(r"(/[\w.@~-]+){2,}", "<path>", t)
    t = re.sub(r"~/[\w./-]*", "<path>", t)
    t = re.sub(r"\s+", " ", t)
    return t[:limit]
