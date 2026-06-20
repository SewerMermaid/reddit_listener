import praw
import requests
import time
import logging
from datetime import datetime
from dotenv import load_dotenv
import os

load_dotenv()

# ============== CONFIGURATION ==============

REDDIT_CONFIG = {
    'client_id': os.getenv('REDDIT_CLIENT_ID'),
    'client_secret': os.getenv('REDDIT_CLIENT_SECRET'),
    'username': os.getenv('REDDIT_USERNAME'),
    'password': os.getenv('REDDIT_PASSWORD'),
    'user_agent': os.getenv('REDDIT_USER_AGENT')
}

# Discord webhooks for different categories
DISCORD_WEBHOOKS = {
    'chess': os.getenv('DISCORD_WEBHOOK_CHESS'),
    'hobbies': os.getenv('DISCORD_WEBHOOK_HOBBIES')
}

# Subreddit configuration
# webhook: which Discord channel to post to
# match_type: 'keywords' or 'title_prefix'
# keywords: list of keywords to match (for match_type='keywords')
# title_prefixes: list of prefixes to match (for match_type='title_prefix')
# flairs: flair filtering (None = accept all)

SUBREDDIT_CONFIG = {
    # Chess subreddits
    'chess': {
        'webhook': 'chess',
        'match_type': 'keywords',
        'keywords': ['gambit'],
        'flairs': ['Miscellaneous', None]
    }, 
    'gardening': {
        'webhook': 'hobbies',
        'match_type': 'title_prefix',
        'keywords': ['tomato', 'raised bed', 'composting', 'pest'],
        'flairs': None
    }
}

# Rate limiting
MIN_SECONDS_BETWEEN_REQUESTS = int(os.getenv('MIN_SECONDS_BETWEEN_REQUESTS', 2))
MIN_SECONDS_BETWEEN_DISCORD = int(os.getenv('MIN_SECONDS_BETWEEN_DISCORD', 1))

# ============== SETUP LOGGING ==============

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s | %(levelname)s | %(message)s',
    handlers=[
        logging.FileHandler('bot.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

# ============== STARTUP VALIDATION ==============

def validate_config():
    missing = []
    for key, val in REDDIT_CONFIG.items():
        if not val:
            missing.append(f'REDDIT_{key.upper()}')
    for name, url in DISCORD_WEBHOOKS.items():
        if not url:
            missing.append(f'DISCORD_WEBHOOK_{name.upper()}')
    if missing:
        raise EnvironmentError(f"Missing required environment variables: {', '.join(missing)}")

# ============== DISCORD ==============

def get_first_paragraph(selftext):
    if not selftext:
        return ""
    paragraphs = [p.strip() for p in selftext.split('\n\n') if p.strip()]
    if paragraphs:
        first = paragraphs[0]
    else:
        first = selftext.split('\n')[0]
    if len(first) > 1000:
        first = first[:997] + "..."
    return first

def send_discord_alert(submission, webhook_name):
    webhook_url = DISCORD_WEBHOOKS.get(webhook_name)
    if not webhook_url:
        logger.error(f"No webhook configured for: {webhook_name}")
        return
    
    title = submission.title
    link = submission.shortlink
    first_paragraph = get_first_paragraph(submission.selftext)
    
    if first_paragraph:
        content = f"@everyone **{title}**\n\n{first_paragraph}\n\n{link}"
    else:
        content = f"@everyone **{title}**\n\n{link}"
    
    payload = {"content": content}
    
    try:
        response = requests.post(webhook_url, json=payload)
        response.raise_for_status()
        logger.info(f"Discord alert sent to #{webhook_name}: {title[:50]}...")
    except requests.exceptions.RequestException as e:
        logger.error(f"Discord alert failed: {e}")
    
    time.sleep(MIN_SECONDS_BETWEEN_DISCORD)

# ============== MATCHING LOGIC ==============

def matches_criteria(submission, subreddit_name):
    config = SUBREDDIT_CONFIG.get(subreddit_name.lower())
    if not config:
        return None
    
    # Check flair filter
    allowed_flairs = config.get('flairs')
    if allowed_flairs is not None:
        post_flair = submission.link_flair_text
        if post_flair not in allowed_flairs and None not in allowed_flairs:
            return None
    
    match_type = config.get('match_type')
    
    if match_type == 'keywords':
        keywords = config.get('keywords', [])
        text = (submission.selftext or '').lower()
        matched = [kw for kw in keywords if kw in text]
        return config['webhook'] if matched else None
    
    elif match_type == 'title_prefix':
        prefixes = config.get('title_prefixes', [])
        title_upper = submission.title.upper()
        for prefix in prefixes:
            if prefix in title_upper:
                return config['webhook']
        return None
    
    return None

# ============== MAIN MONITOR ==============

def monitor_subreddits():
    validate_config()

    reddit = praw.Reddit(**REDDIT_CONFIG)
    
    subreddit_names = '+'.join(SUBREDDIT_CONFIG.keys())
    subreddit = reddit.subreddit(subreddit_names)
    
    logger.info(f"Starting monitor for: r/{subreddit_names}")
    logger.info(f"Webhooks configured: {list(DISCORD_WEBHOOKS.keys())}")
    
    while True:
        try:
            for submission in subreddit.stream.submissions(skip_existing=True):
                sub_name = str(submission.subreddit).lower()
                webhook = matches_criteria(submission, sub_name)
                
                if webhook:
                    logger.info(f"Match in r/{sub_name}: {submission.title[:60]}")
                    send_discord_alert(submission, webhook)
                
                time.sleep(MIN_SECONDS_BETWEEN_REQUESTS)
                
        except Exception as e:
            logger.error(f"Error in stream: {e}")
            logger.info("Restarting in 30 seconds...")
            time.sleep(30)

if __name__ == "__main__":
    monitor_subreddits()
