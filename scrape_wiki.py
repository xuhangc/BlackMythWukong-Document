"""
Black Myth: Wukong Wiki Scraper
Scrapes content from Fandom and Fextralife wikis, organizes into structured Markdown.
"""

import os
import re
import time
import json
import requests
from urllib.parse import quote, unquote, urljoin
from bs4 import BeautifulSoup
from collections import defaultdict

# Configuration
OUTPUT_DIR = os.path.dirname(os.path.abspath(__file__))
FANDOM_API = "https://blackmythwukong.fandom.com/api.php"
FEXTRALIFE_BASE = "https://blackmythwukong.wiki.fextralife.com"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
}
DELAY = 0.3

CATEGORIES = [
    "Bosses", "NPCs", "Weapons", "Armor", "Items",
    "Spells", "Spirits", "Locations", "Enemies", "Lore",
    "Mechanics", "Misc"
]

# Classification keywords
BOSS_KEYWORDS = [
    "boss", "大圣", "真人", "大王", "魔王", "chief", "king", "lord",
    "demon", "dragon", "tiger", "headless", "chapter boss",
    "yaoguai king", "yaoguai chief", "secret boss"
]
NPC_KEYWORDS = [
    "npc", "merchant", "vendor", "keeper", "zhu bajie", "sha wujing",
    "erlang", "old man", "traveler", "monk", "buddha"
]
WEAPON_KEYWORDS = [
    "weapon", "staff", "棒", "pillar", "blade", "sword", "spear",
    "bronze", "iron", "gold", "jingubang", "cudgel"
]
ARMOR_KEYWORDS = [
    "armor", "set", "helm", "cuirass", "gauntlet", "greaves",
    "outfit", "equipment set", "armet"
]
ITEM_KEYWORDS = [
    "item", "consumable", "medicine", "gourd", "pill", "wine",
    "material", "craft", "ingredient", "celestial", "soaking"
]
SPELL_KEYWORDS = [
    "spell", "ability", "skill", "神通", "transformation", "stance",
    "focus", "spirit", "immobilize", "pluck", "rock solid",
    "cloud step", "a]pillar", "thrust"
]
SPIRIT_KEYWORDS = [
    "spirit", "精魄", "vessel", "soul", "absorb"
]
LOCATION_KEYWORDS = [
    "location", "chapter", "area", "mountain", "temple", "forest",
    "cave", "village", "黑风山", "黄风岭", "palace", "kingdom",
    "path", "realm", "region", "map"
]
ENEMY_KEYWORDS = [
    "enemy", "yaoguai", "mob", "creature", "soldier", "guard",
    "wolf", "rat", "stone", "lesser"
]
LORE_KEYWORDS = [
    "lore", "story", "tale", "legend", "journey", "west",
    "monkey king", "wukong", "history", "myth", "传说"
]
MECHANICS_KEYWORDS = [
    "mechanic", "guide", "tutorial", "combat", "dodge", "parry",
    "stamina", "mana", "focus point", "controls", "system",
    "walkthrough", "tips", "build", "stat"
]


def classify_page(title, content=""):
    """Classify a page into a category based on title and content."""
    title_lower = title.lower()
    content_lower = content.lower()[:2000] if content else ""
    combined = title_lower + " " + content_lower

    # Check in priority order
    if any(kw in combined for kw in BOSS_KEYWORDS):
        # Distinguish between bosses and regular enemies
        if any(kw in combined for kw in ["boss", "king", "chief", "大圣", "真人", "大王", "lord", "secret boss", "yaoguai king"]):
            return "Bosses"
    if any(kw in combined for kw in SPIRIT_KEYWORDS):
        return "Spirits"
    if any(kw in combined for kw in SPELL_KEYWORDS):
        return "Spells"
    if any(kw in combined for kw in WEAPON_KEYWORDS):
        return "Weapons"
    if any(kw in combined for kw in ARMOR_KEYWORDS):
        return "Armor"
    if any(kw in combined for kw in ITEM_KEYWORDS):
        return "Items"
    if any(kw in combined for kw in NPC_KEYWORDS):
        return "NPCs"
    if any(kw in combined for kw in LOCATION_KEYWORDS):
        return "Locations"
    if any(kw in combined for kw in ENEMY_KEYWORDS):
        return "Enemies"
    if any(kw in combined for kw in LORE_KEYWORDS):
        return "Lore"
    if any(kw in combined for kw in MECHANICS_KEYWORDS):
        return "Mechanics"
    return "Misc"


def sanitize_filename(title):
    """Convert a title to a valid filename."""
    name = title.replace(" ", "_")
    name = re.sub(r'[<>:"/\\|?*]', '', name)
    name = re.sub(r'_+', '_', name)
    name = name.strip('_.')
    if len(name) > 100:
        name = name[:100]
    return name


def strip_wikitext(text):
    """Convert wikitext to clean markdown."""
    if not text:
        return ""

    # Remove categories
    text = re.sub(r'\[\[Category:[^\]]*\]\]', '', text)

    # Remove file/image links
    text = re.sub(r'\[\[File:[^\]]*\]\]', '', text)
    text = re.sub(r'\[\[Image:[^\]]*\]\]', '', text)

    # Convert internal links [[Link|Display]] -> Display
    text = re.sub(r'\[\[([^\]|]*)\|([^\]]*)\]\]', r'\2', text)
    # Convert internal links [[Link]] -> Link
    text = re.sub(r'\[\[([^\]]*)\]\]', r'\1', text)

    # Convert external links [url text] -> text
    text = re.sub(r'\[https?://[^\s\]]+ ([^\]]*)\]', r'\1', text)
    text = re.sub(r'\[https?://[^\]]*\]', '', text)

    # Remove templates like {{xxx}} but try to extract useful content
    # Handle infobox templates - extract parameters
    def extract_template_params(match):
        content = match.group(1)
        if '|' not in content:
            return ''
        parts = content.split('|')
        result = []
        for part in parts[1:]:
            if '=' in part:
                key, _, val = part.partition('=')
                key = key.strip()
                val = val.strip()
                if val and key not in ['image', 'icon', 'width', 'height', 'style']:
                    result.append(f"- **{key}**: {val}")
        return '\n'.join(result)

    # Remove nested templates first (simple ones)
    text = re.sub(r'\{\{[^{}]*\}\}', '', text)
    text = re.sub(r'\{\{[^{}]*\}\}', '', text)  # Second pass for nested

    # Convert wikitext headers
    text = re.sub(r'=====\s*([^=]+)\s*=====', r'##### \1', text)
    text = re.sub(r'====\s*([^=]+)\s*====', r'#### \1', text)
    text = re.sub(r'===\s*([^=]+)\s*===', r'### \1', text)
    text = re.sub(r'==\s*([^=]+)\s*==', r'## \1', text)

    # Convert bold/italic
    text = re.sub(r"'''([^']+)'''", r'**\1**', text)
    text = re.sub(r"''([^']+)''", r'*\1*', text)

    # Convert bullet lists
    text = re.sub(r'^\*\*\*\*', '        -', text, flags=re.MULTILINE)
    text = re.sub(r'^\*\*\*', '      -', text, flags=re.MULTILINE)
    text = re.sub(r'^\*\*', '    -', text, flags=re.MULTILINE)
    text = re.sub(r'^\*', '-', text, flags=re.MULTILINE)

    # Convert numbered lists
    text = re.sub(r'^####', '        1.', text, flags=re.MULTILINE)
    text = re.sub(r'^###', '      1.', text, flags=re.MULTILINE)
    text = re.sub(r'^##(?!=)', '    1.', text, flags=re.MULTILINE)
    text = re.sub(r'^#(?!=)', '1.', text, flags=re.MULTILINE)

    # Remove HTML tags
    text = re.sub(r'<ref[^>]*>.*?</ref>', '', text, flags=re.DOTALL)
    text = re.sub(r'<ref[^/]*/>', '', text)
    text = re.sub(r'<br\s*/?>', '\n', text)
    text = re.sub(r'<[^>]+>', '', text)

    # Remove __NOTOC__ and similar
    text = re.sub(r'__[A-Z]+__', '', text)

    # Clean up multiple newlines
    text = re.sub(r'\n{3,}', '\n\n', text)

    return text.strip()


def html_to_markdown(soup_element):
    """Convert a BeautifulSoup element to markdown."""
    if not soup_element:
        return ""

    # Remove script, style, nav elements
    for tag in soup_element.find_all(['script', 'style', 'nav', 'aside']):
        tag.decompose()

    lines = []

    for element in soup_element.children:
        if hasattr(element, 'name'):
            if element.name in ['h1', 'h2', 'h3', 'h4', 'h5']:
                level = int(element.name[1])
                text = element.get_text(strip=True)
                if text:
                    lines.append(f"\n{'#' * level} {text}\n")
            elif element.name == 'p':
                text = element.get_text(strip=True)
                if text:
                    lines.append(f"\n{text}\n")
            elif element.name in ['ul', 'ol']:
                for li in element.find_all('li', recursive=False):
                    text = li.get_text(strip=True)
                    if text:
                        prefix = "-" if element.name == 'ul' else "1."
                        lines.append(f"{prefix} {text}")
            elif element.name == 'table':
                rows = element.find_all('tr')
                if rows:
                    for i, row in enumerate(rows):
                        cells = row.find_all(['th', 'td'])
                        cell_texts = [c.get_text(strip=True) for c in cells]
                        if cell_texts:
                            lines.append("| " + " | ".join(cell_texts) + " |")
                            if i == 0:
                                lines.append("| " + " | ".join(["---"] * len(cell_texts)) + " |")
            elif element.name == 'div':
                text = html_to_markdown(element)
                if text:
                    lines.append(text)
            else:
                text = element.get_text(strip=True)
                if text and len(text) > 10:
                    lines.append(text)
        elif hasattr(element, 'strip'):
            text = element.strip()
            if text:
                lines.append(text)

    return '\n'.join(lines)


# ============== FANDOM SCRAPER ==============

def fandom_get_all_pages():
    """Get all page titles from Fandom wiki."""
    pages = []
    params = {
        "action": "query",
        "list": "allpages",
        "aplimit": "500",
        "format": "json"
    }

    print("[Fandom] Fetching page list...")
    while True:
        try:
            resp = requests.get(FANDOM_API, params=params, headers=HEADERS, timeout=30)
            data = resp.json()
        except Exception as e:
            print(f"  Error fetching page list: {e}")
            break

        if "query" in data and "allpages" in data["query"]:
            batch = data["query"]["allpages"]
            pages.extend(batch)
            print(f"  Got {len(batch)} pages (total: {len(pages)})")

        if "continue" in data and "apcontinue" in data["continue"]:
            params["apcontinue"] = data["continue"]["apcontinue"]
            time.sleep(DELAY)
        else:
            break

    return pages


def fandom_fetch_page_contents(titles):
    """Fetch content for a batch of page titles."""
    results = {}
    # Process in batches of 50
    for i in range(0, len(titles), 50):
        batch = titles[i:i+50]
        titles_str = "|".join(batch)
        params = {
            "action": "query",
            "titles": titles_str,
            "prop": "revisions",
            "rvprop": "content",
            "format": "json",
            "rvslots": "main"
        }

        try:
            resp = requests.get(FANDOM_API, params=params, headers=HEADERS, timeout=30)
            data = resp.json()
        except Exception as e:
            print(f"  Error fetching batch {i//50 + 1}: {e}")
            time.sleep(DELAY)
            continue

        if "query" in data and "pages" in data["query"]:
            for page_id, page_data in data["query"]["pages"].items():
                if int(page_id) < 0:
                    continue
                title = page_data.get("title", "")
                revisions = page_data.get("revisions", [])
                if revisions:
                    # Handle both old and new API format
                    rev = revisions[0]
                    if "slots" in rev and "main" in rev["slots"]:
                        content = rev["slots"]["main"].get("*", "")
                    elif "*" in rev:
                        content = rev["*"]
                    else:
                        content = ""
                    results[title] = content

        print(f"  Fetched batch {i//50 + 1}/{(len(titles) + 49)//50} ({len(results)} pages total)")
        time.sleep(DELAY)

    return results


def scrape_fandom():
    """Scrape all content from Fandom wiki."""
    print("\n" + "=" * 60)
    print("SCRAPING FANDOM WIKI")
    print("=" * 60)

    pages = fandom_get_all_pages()
    if not pages:
        print("[Fandom] No pages found!")
        return {}

    # Filter out non-content pages
    skip_prefixes = ["User:", "Template:", "Module:", "MediaWiki:", "File:", "Category:",
                     "Thread:", "Message Wall:", "Board:", "Blog:"]
    filtered_titles = []
    for p in pages:
        title = p["title"]
        if not any(title.startswith(prefix) for prefix in skip_prefixes):
            filtered_titles.append(title)

    print(f"[Fandom] {len(filtered_titles)} content pages to fetch")

    contents = fandom_fetch_page_contents(filtered_titles)
    print(f"[Fandom] Retrieved {len(contents)} pages with content")

    # Process into structured data
    processed = {}
    for title, wikitext in contents.items():
        if not wikitext or len(wikitext.strip()) < 20:
            continue
        # Check for redirects
        if wikitext.strip().upper().startswith("#REDIRECT"):
            continue

        clean_content = strip_wikitext(wikitext)
        if len(clean_content.strip()) < 10:
            continue

        processed[title] = {
            "title": title,
            "content": clean_content,
            "source": "Fandom"
        }

    print(f"[Fandom] Processed {len(processed)} pages")
    return processed


# ============== FEXTRALIFE SCRAPER ==============

def fextralife_get_links(url):
    """Get all wiki page links from a Fextralife page."""
    links = set()
    try:
        resp = requests.get(url, headers=HEADERS, timeout=30)
        if resp.status_code != 200:
            print(f"  Status {resp.status_code} for {url}")
            return links
        soup = BeautifulSoup(resp.text, 'html.parser')

        # Find links that point to wiki pages
        for a in soup.find_all('a', href=True):
            href = a['href']
            if href.startswith('/') and not href.startswith('//'):
                full_url = FEXTRALIFE_BASE + href
                # Filter out non-content pages
                skip = ['/register', '/login', '/search', '/edit', '/history',
                        '/talk', '/file:', '/user:', '#', 'javascript:',
                        '/Special:', '/Admin']
                if not any(s in href.lower() for s in skip):
                    links.add(full_url)
            elif href.startswith(FEXTRALIFE_BASE):
                skip = ['/register', '/login', '/search', '/edit', '/history',
                        '/talk', '/file:', '/user:', '#', 'javascript:',
                        '/Special:', '/Admin']
                if not any(s in href.lower() for s in skip):
                    links.add(href)
    except Exception as e:
        print(f"  Error getting links from {url}: {e}")

    return links


def fextralife_scrape_page(url):
    """Scrape content from a single Fextralife page."""
    try:
        resp = requests.get(url, headers=HEADERS, timeout=30)
        if resp.status_code != 200:
            return None
        soup = BeautifulSoup(resp.text, 'html.parser')

        # Get title
        title_elem = soup.find('h1', class_='wiki-title') or soup.find('h1')
        if not title_elem:
            title_elem = soup.find('title')
        title = title_elem.get_text(strip=True) if title_elem else ""
        title = title.replace(" | Black Myth Wukong Wiki", "").replace(" - Black Myth: Wukong Wiki", "").strip()

        if not title:
            # Extract from URL
            path = url.replace(FEXTRALIFE_BASE + "/", "")
            title = unquote(path).replace("+", " ")

        # Get main content
        content_div = (
            soup.find('div', class_='wiki-content') or
            soup.find('div', id='wiki-content-block') or
            soup.find('div', class_='col-sm-12') or
            soup.find('article') or
            soup.find('main')
        )

        if not content_div:
            return None

        content = html_to_markdown(content_div)
        if len(content.strip()) < 30:
            return None

        return {
            "title": title,
            "content": content,
            "source": "Fextralife",
            "url": url
        }
    except Exception as e:
        print(f"  Error scraping {url}: {e}")
        return None


def scrape_fextralife():
    """Scrape content from Fextralife wiki."""
    print("\n" + "=" * 60)
    print("SCRAPING FEXTRALIFE WIKI")
    print("=" * 60)

    # Start pages to crawl for links
    start_urls = [
        f"{FEXTRALIFE_BASE}/Black+Myth+Wukong+Wiki",
        f"{FEXTRALIFE_BASE}/Bosses",
        f"{FEXTRALIFE_BASE}/Weapons",
        f"{FEXTRALIFE_BASE}/Armor",
        f"{FEXTRALIFE_BASE}/Items",
        f"{FEXTRALIFE_BASE}/Spells",
        f"{FEXTRALIFE_BASE}/NPCs",
        f"{FEXTRALIFE_BASE}/Enemies",
        f"{FEXTRALIFE_BASE}/Locations",
        f"{FEXTRALIFE_BASE}/Spirits",
        f"{FEXTRALIFE_BASE}/Guides",
        f"{FEXTRALIFE_BASE}/Lore",
        f"{FEXTRALIFE_BASE}/Skills",
        f"{FEXTRALIFE_BASE}/Equipment",
        f"{FEXTRALIFE_BASE}/Materials",
        f"{FEXTRALIFE_BASE}/Key+Items",
        f"{FEXTRALIFE_BASE}/Consumables",
        f"{FEXTRALIFE_BASE}/Chapter+1",
        f"{FEXTRALIFE_BASE}/Chapter+2",
        f"{FEXTRALIFE_BASE}/Chapter+3",
        f"{FEXTRALIFE_BASE}/Chapter+4",
        f"{FEXTRALIFE_BASE}/Chapter+5",
        f"{FEXTRALIFE_BASE}/Chapter+6",
        f"{FEXTRALIFE_BASE}/Builds",
        f"{FEXTRALIFE_BASE}/Combat",
    ]

    # Collect all links
    all_links = set()
    print("[Fextralife] Collecting links from category pages...")
    for url in start_urls:
        links = fextralife_get_links(url)
        all_links.update(links)
        print(f"  {url.split('/')[-1]}: {len(links)} links (total unique: {len(all_links)})")
        time.sleep(DELAY)

    # Also get links from pages we found (one level deep)
    print(f"[Fextralife] Found {len(all_links)} unique links, doing second pass on top pages...")
    second_pass_urls = list(all_links)[:50]  # Limit second pass
    for url in second_pass_urls:
        new_links = fextralife_get_links(url)
        all_links.update(new_links)
        time.sleep(DELAY)

    print(f"[Fextralife] Total unique links to scrape: {len(all_links)}")

    # Scrape individual pages
    processed = {}
    count = 0
    for url in all_links:
        result = fextralife_scrape_page(url)
        if result and result["title"]:
            processed[result["title"]] = result
            count += 1
            if count % 20 == 0:
                print(f"  Scraped {count} pages...")
        time.sleep(DELAY)

    print(f"[Fextralife] Successfully scraped {len(processed)} pages")
    return processed


# ============== MERGE & OUTPUT ==============

def merge_content(fandom_data, fextralife_data):
    """Merge content from both sources."""
    merged = {}

    # Add all Fandom pages
    for title, data in fandom_data.items():
        merged[title] = data

    # Merge Fextralife pages
    for title, data in fextralife_data.items():
        # Check if we already have this page (case-insensitive match)
        existing_key = None
        for key in merged:
            if key.lower() == title.lower():
                existing_key = key
                break

        if existing_key:
            # Merge content
            existing = merged[existing_key]
            merged_content = f"# {existing_key}\n\n"
            merged_content += f"## Source: Fandom Wiki\n\n{existing['content']}\n\n"
            merged_content += f"---\n\n## Source: Fextralife Wiki\n\n{data['content']}\n"
            merged[existing_key] = {
                "title": existing_key,
                "content": merged_content,
                "source": "Both"
            }
        else:
            merged[title] = data

    return merged


def write_output(merged_data):
    """Write all pages to categorized markdown files."""
    print("\n" + "=" * 60)
    print("WRITING OUTPUT FILES")
    print("=" * 60)

    # Create category directories
    for cat in CATEGORIES:
        cat_dir = os.path.join(OUTPUT_DIR, cat)
        os.makedirs(cat_dir, exist_ok=True)

    # Classify and write pages
    category_files = defaultdict(list)

    for title, data in merged_data.items():
        content = data.get("content", "")
        category = classify_page(title, content)

        filename = sanitize_filename(title) + ".md"
        filepath = os.path.join(OUTPUT_DIR, category, filename)

        # Build markdown content
        md_content = f"# {title}\n\n"
        if data.get("source") == "Both":
            md_content += content  # Already formatted with both sources
        else:
            md_content += f"*Source: {data.get('source', 'Unknown')}*\n\n"
            md_content += content

        try:
            with open(filepath, 'w', encoding='utf-8') as f:
                f.write(md_content)
            category_files[category].append((title, filename))
        except Exception as e:
            print(f"  Error writing {filepath}: {e}")

    # Print summary
    print("\nFiles per category:")
    total = 0
    for cat in CATEGORIES:
        count = len(category_files[cat])
        total += count
        print(f"  {cat}: {count} files")
    print(f"  TOTAL: {total} files")

    return category_files


def write_readme(category_files):
    """Generate README.md with navigation."""
    readme_path = os.path.join(OUTPUT_DIR, "README.md")

    lines = []
    lines.append("# Black Myth: Wukong - Wiki Documentation\n")
    lines.append("This repository contains organized documentation from Black Myth: Wukong wikis.\n")
    lines.append("Content sourced from [Fandom Wiki](https://blackmythwukong.fandom.com) and [Fextralife Wiki](https://blackmythwukong.wiki.fextralife.com).\n")
    lines.append("---\n")
    lines.append("## Table of Contents\n")

    total_files = sum(len(files) for files in category_files.values())
    lines.append(f"**Total pages: {total_files}**\n")

    for cat in CATEGORIES:
        files = sorted(category_files.get(cat, []), key=lambda x: x[0])
        if files:
            lines.append(f"\n### {cat} ({len(files)} pages)\n")
            for title, filename in files:
                link = f"{cat}/{filename}"
                lines.append(f"- [{title}]({link})")

    lines.append("\n---\n")
    lines.append("*Generated by automated wiki scraper.*\n")

    with open(readme_path, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines))

    print(f"\nREADME.md written with {total_files} total entries")


# ============== MAIN ==============

def main():
    print("Black Myth: Wukong Wiki Scraper")
    print("=" * 60)

    # Step 1: Scrape Fandom
    fandom_data = scrape_fandom()

    # Step 2: Scrape Fextralife
    fextralife_data = scrape_fextralife()

    # Step 3: Merge
    print("\n" + "=" * 60)
    print("MERGING CONTENT")
    print("=" * 60)
    merged = merge_content(fandom_data, fextralife_data)
    print(f"Total merged pages: {len(merged)}")

    # Step 4: Write output
    category_files = write_output(merged)

    # Step 5: Write README
    write_readme(category_files)

    print("\n" + "=" * 60)
    print("DONE!")
    print("=" * 60)


if __name__ == "__main__":
    main()
