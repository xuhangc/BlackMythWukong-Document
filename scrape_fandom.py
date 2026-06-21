import requests
import time
import os
import re
import json

API = "https://blackmythwukong.fandom.com/api.php"
OUTPUT = "."  # Current directory is Folders/BlackMythWukong-Document/
DELAY = 0.3

CATEGORIES = {
    "Bosses": ["boss", "king", "lord", "demon", "saint", "great sage", "tiger", "dragon", "yaoguai king"],
    "NPCs": ["npc", "merchant", "keeper", "zhu bajie", "old man", "monk", "maiden"],
    "Weapons": ["weapon", "staff", "pillar", "blade", "cudgel", "spear", "sword"],
    "Armor": ["armor", "set", "gear", "outfit", "cuirass", "helm", "gauntlet"],
    "Items": ["item", "material", "medicine", "wine", "gourd", "pill", "craft"],
    "Spells": ["spell", "ability", "transformation", "skill", "stance", "immobilize", "pluck"],
    "Spirits": ["spirit", "vessel"],
    "Locations": ["location", "area", "chapter", "mountain", "temple", "cave", "forest", "lake", "village"],
    "Enemies": ["enemy", "yaoguai", "lesser", "elite"],
    "Lore": ["lore", "tale", "legend", "journey", "story", "myth"],
    "Mechanics": ["mechanic", "system", "combat", "upgrade", "crafting", "meditation"],
}

SESSION = requests.Session()
SESSION.headers.update({
    "User-Agent": "BlackMythWukongWikiScraper/1.0 (Educational/Documentation)"
})


def fetch_all_pages():
    """Step 1: Get ALL page titles using allpages API."""
    pages = []
    params = {
        "action": "query",
        "list": "allpages",
        "aplimit": "500",
        "format": "json",
    }

    while True:
        try:
            resp = SESSION.get(API, params=params, timeout=30)
            resp.raise_for_status()
            data = resp.json()
        except Exception as e:
            print(f"  Error fetching page list: {e}, retrying...")
            time.sleep(2)
            try:
                resp = SESSION.get(API, params=params, timeout=30)
                resp.raise_for_status()
                data = resp.json()
            except Exception as e2:
                print(f"  Retry failed: {e2}, skipping batch")
                break

        allpages = data.get("query", {}).get("allpages", [])
        for p in allpages:
            pages.append(p["title"])

        print(f"  Fetched {len(pages)} page titles so far...")

        if "continue" in data:
            params["apcontinue"] = data["continue"]["apcontinue"]
        else:
            break

        time.sleep(DELAY)

    return pages


def fetch_page_contents(titles):
    """Step 2: Batch fetch page content, 50 titles per batch."""
    contents = {}
    batches = [titles[i:i+50] for i in range(0, len(titles), 50)]

    for idx, batch in enumerate(batches):
        params = {
            "action": "query",
            "titles": "|".join(batch),
            "prop": "revisions",
            "rvprop": "content",
            "format": "json",
        }

        try:
            resp = SESSION.get(API, params=params, timeout=30)
            resp.raise_for_status()
            data = resp.json()
        except Exception as e:
            print(f"  Error fetching batch {idx+1}: {e}, retrying...")
            time.sleep(2)
            try:
                resp = SESSION.get(API, params=params, timeout=30)
                resp.raise_for_status()
                data = resp.json()
            except Exception as e2:
                print(f"  Retry failed: {e2}, skipping batch {idx+1}")
                continue

        query_pages = data.get("query", {}).get("pages", {})
        for page_id, page_data in query_pages.items():
            if int(page_id) < 0:
                continue  # Missing page
            title = page_data.get("title", "")
            revisions = page_data.get("revisions", [])
            if revisions:
                content = revisions[0].get("*", "")
                contents[title] = content

        if (idx + 1) % 5 == 0 or idx == len(batches) - 1:
            print(f"  Fetched content: batch {idx+1}/{len(batches)} ({len(contents)} pages total)")

        time.sleep(DELAY)

    return contents


def parse_wikitext_to_markdown(wikitext, title):
    """Step 3: Parse wikitext to markdown."""
    if not wikitext:
        return ""

    text = wikitext

    # Extract description from templates before removing them
    description = ""
    desc_match = re.search(r'\|description\s*=\s*([^\n|}\]]+)', text)
    if desc_match:
        description = desc_match.group(1).strip()

    # Remove [[Category:...]]
    text = re.sub(r'\[\[Category:[^\]]*\]\]', '', text)

    # Convert [[link|text]] to text, [[link]] to link
    text = re.sub(r'\[\[([^\]|]+)\|([^\]]+)\]\]', r'\2', text)
    text = re.sub(r'\[\[([^\]]+)\]\]', r'\1', text)

    # Convert '''bold''' to **bold**
    text = re.sub(r"'''([^']+)'''", r'**\1**', text)
    # Convert ''italic'' to *italic*
    text = re.sub(r"''([^']+)''", r'*\1*', text)

    # Remove {{templates}} (handle nested braces simply)
    # Remove simple templates first
    for _ in range(5):  # Multiple passes for nested templates
        new_text = re.sub(r'\{\{[^{}]*\}\}', '', text)
        if new_text == text:
            break
        text = new_text

    # Convert headings: ==Section== to ## Section
    text = re.sub(r'^={5}\s*(.+?)\s*={5}', r'##### \1', text, flags=re.MULTILINE)
    text = re.sub(r'^={4}\s*(.+?)\s*={4}', r'#### \1', text, flags=re.MULTILINE)
    text = re.sub(r'^={3}\s*(.+?)\s*={3}', r'### \1', text, flags=re.MULTILINE)
    text = re.sub(r'^={2}\s*(.+?)\s*={2}', r'## \1', text, flags=re.MULTILINE)

    # Remove <ref>...</ref> tags
    text = re.sub(r'<ref[^>]*>.*?</ref>', '', text, flags=re.DOTALL)
    text = re.sub(r'<ref[^/]*/>', '', text)

    # Strip remaining HTML tags
    text = re.sub(r'<[^>]+>', '', text)

    # Convert bullet lists: * item -> - item
    text = re.sub(r'^\*\s*', '- ', text, flags=re.MULTILINE)

    # Convert numbered lists: # item -> 1. item
    text = re.sub(r'^#\s*', '1. ', text, flags=re.MULTILINE)

    # Clean up excessive blank lines
    text = re.sub(r'\n{4,}', '\n\n\n', text)

    # Build final markdown
    md = f"# {title}\n\n"

    if description:
        md += f"## In-Game Description\n\n> {description}\n\n"

    md += text.strip()
    md += "\n\n---\n*Source: Black Myth: Wukong Fandom Wiki*\n"

    return md


def classify_page(title, content):
    """Step 4: Classify pages into categories based on title and content."""
    check_text = (title + " " + (content or "")[:500]).lower()

    for category, keywords in CATEGORIES.items():
        for kw in keywords:
            if kw in check_text:
                return category

    return "Misc"


def sanitize_filename(title):
    """Sanitize title for use as filename."""
    # Replace problematic characters with underscores
    name = re.sub(r'[<>:"/\\|?*]', '_', title)
    name = re.sub(r'\s+', '_', name)
    name = re.sub(r'_+', '_', name)
    name = name.strip('_')
    # Limit length
    if len(name) > 100:
        name = name[:100]
    return name + ".md"


def write_files(classified_pages):
    """Step 5: Write markdown files to categorized directories."""
    stats = {}

    for title, (category, markdown) in classified_pages.items():
        category_dir = os.path.join(OUTPUT, category)
        os.makedirs(category_dir, exist_ok=True)

        filename = sanitize_filename(title)
        filepath = os.path.join(category_dir, filename)

        with open(filepath, "w", encoding="utf-8") as f:
            f.write(markdown)

        stats[category] = stats.get(category, 0) + 1

    return stats


def generate_readme(classified_pages, stats):
    """Step 6: Generate README.md."""
    readme = "# Black Myth: Wukong - Wiki Document Collection\n\n"
    readme += "A comprehensive collection of game information scraped from the "
    readme += "Black Myth: Wukong Fandom Wiki. This repository contains detailed "
    readme += "documentation about bosses, NPCs, weapons, armor, items, spells, "
    readme += "spirits, locations, enemies, lore, and game mechanics.\n\n"
    readme += f"**Total Pages:** {len(classified_pages)}\n\n"

    # Sort categories by count
    sorted_cats = sorted(stats.items(), key=lambda x: -x[1])

    for category, count in sorted_cats:
        readme += f"## {category} ({count} files)\n\n"

        # Get pages in this category
        cat_pages = [(title, data) for title, data in classified_pages.items() if data[0] == category]
        cat_pages.sort(key=lambda x: x[0])

        for title, (cat, _) in cat_pages:
            filename = sanitize_filename(title)
            readme += f"- [{title}]({category}/{filename})\n"

        readme += "\n"

    readme += "---\n*Auto-generated from Black Myth: Wukong Fandom Wiki*\n"

    with open(os.path.join(OUTPUT, "README.md"), "w", encoding="utf-8") as f:
        f.write(readme)


def main():
    print("=" * 60)
    print("Black Myth: Wukong Fandom Wiki Scraper")
    print("=" * 60)

    # Step 1: Fetch all page titles
    print("\n[Step 1] Fetching all page titles...")
    titles = fetch_all_pages()
    print(f"  Total pages found: {len(titles)}")

    if not titles:
        print("ERROR: No pages found. Exiting.")
        return

    # Step 2: Fetch page contents
    print(f"\n[Step 2] Fetching page contents ({len(titles)} pages)...")
    contents = fetch_page_contents(titles)
    print(f"  Successfully fetched: {len(contents)} pages")

    # Step 3 & 4: Parse and classify
    print("\n[Step 3-4] Parsing wikitext and classifying pages...")
    classified_pages = {}
    for i, (title, wikitext) in enumerate(contents.items()):
        markdown = parse_wikitext_to_markdown(wikitext, title)
        category = classify_page(title, wikitext)
        classified_pages[title] = (category, markdown)

        if (i + 1) % 50 == 0:
            print(f"  Processed {i+1}/{len(contents)} pages...")

    print(f"  Classified {len(classified_pages)} pages")

    # Step 5: Write files
    print("\n[Step 5] Writing markdown files...")
    stats = write_files(classified_pages)
    print(f"  Files written successfully")

    # Step 6: Generate README
    print("\n[Step 6] Generating README.md...")
    generate_readme(classified_pages, stats)
    print("  README.md generated")

    # Final statistics
    print("\n" + "=" * 60)
    print("FINAL STATISTICS")
    print("=" * 60)
    print(f"Total files created: {len(classified_pages)}")
    print(f"\nFiles per category:")
    for cat, count in sorted(stats.items(), key=lambda x: -x[1]):
        print(f"  {cat}: {count}")
    print("=" * 60)


if __name__ == "__main__":
    main()
