# photo_sort

A modern, fast, and beautiful desktop application to help you clean up, rename, and rank your photo collections.

## Features: 

1. Duplicate Deleter: Finds visually similar photos using perceptual hashing (pHash). Displays them side-by-side with resolution info so you can easily keep the best one and move the rest to a safe trash folder.
2. Name Normaliser: Flattens all photos from subfolders to the root directory and renames them to YYYY_MM_DD_ID based on EXIF metadata dates.
3. Photo Ranker: Scroll through your photos one by one and rate them instantly using keyboard shortcuts (1 to 5). Ratings are prepended to the filename (e.g., $$$$_2023_10_25_1.jpg).

## Quick Start

Create and activate a virtual environment:
```bash
python3 -m venv venv
source venv/bin/activate
```
Install dependencies:
```bash
pip install -r requirements.txt
```
Run the app:
```bash
python3 photo_sort.py
```
## Keyboard Shortcuts

Duplicate Deleter

     ← : Delete Left
     → : Delete Right
     B : Keep Both
     D : Delete Both

Photo Ranker

     1 to 5 : Rate photo and move to next
     ← : Previous photo
     → : Skip photo

## Author
Mano D