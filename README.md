# sortify
 
 --- WORK IN PROGRESS --- 

Desktop app used to manage, sort and classify locally stored images.
It works with PNG and JPG images. Tags are stored in the image's own metadata: a `keywords` text chunk for PNG ([PngInfo](https://pillow.readthedocs.io/en/stable/_modules/PIL/PngImagePlugin.html) from Pillow) and the EXIF `UserComment` field for JPG (`piexif`).

## Download (Windows)

Get the latest version from the [Releases page](https://github.com/fuertesvic/sortify/releases): download `SortiFy.zip` under *Assets*, unzip it anywhere and double-click `SortiFy.exe`. No Python needed. The first time, Windows may warn that the app isn't signed: click *More info* → *Run anyway*.

It has a GUI which allows the user to:  

·Navigate a folder and view metadata tags  
·Select one/multiple file(s) in the folder and add a tag.  
·Select all files in the folder to perform a further action  
·Remove a specific tag from a single image  
·Remove all tags from the selected image(s)  
·Search in one or more folders (optionally with their subfolders) for image(s) containing all, or any, of one or more specific tags.  
·Copy the selected images into one folder per tag (e.g. `Per etiquetes\fire`, `Per etiquetes\water`), leaving the originals as they are.  

The user can define tags and add then to img metadata and then perform actions such as searching all images with a specific tag.  

## Keyboard shortcuts

Main menu:

| Key | Action |
|---|---|
| `O` | Browse a folder |
| `Ctrl+F` | Search images by one or more tags |
| `Ctrl+Q` | Quit |

Search dialog:

| Key | Action |
|---|---|
| `Up` / `Down` | Images with all of the tags / with any of them |
| `Alt+W` | Exact tags on / off (the `ab` icon). When off, the start of a word is enough: `tag` finds `tag1` and `my tag` |
| `Enter` | Search |
| `Esc` | Cancel |

Recent folders (shown when choosing a folder, once there are any):

| Key | Action |
|---|---|
| `Up` / `Down` | Move between folders |
| `Enter` | Open the folder |
| `O` | Choose another folder |
| `Delete` | Take the folder off the list (the folder itself isn't touched) |
| `Esc` | Cancel |

When searching, several folders can be chosen:

| Key | Action |
|---|---|
| `Space` | Mark / unmark the folder |
| `Enter` | Search the marked folders, or the highlighted one if none is marked |
| `O` | Add another folder to the list |
| `S` | Include / leave out the subfolders (then only `.png`, `.jpg` and `.jpeg` files are searched) |

Choosing another folder:

| Key | Action |
|---|---|
| `Up` / `Down`, or typing a name | Move between folders |
| `Right` / double-click | Go into the folder |
| `Left` | Go up one level (above `C:`, all the drives) |
| `Enter` | Choose the highlighted folder, or the current one if it has no subfolders |
| `Ctrl+O` | Use the system's folder window instead |
| `Esc` | Cancel |

Folder / search view:

| Key | Action |
|---|---|
| `Up` / `Down` | Move between images |
| `Shift+Up` / `Shift+Down` | Select several images |
| `Ctrl+A` | Select all |
| `Enter` / double-click | Open the image in the default viewer (further opens are ignored for 2 seconds) |
| Double-click on the tags | Edit the image's tags inline (`Enter` saves, `Esc` cancels) |
| `T` | One image selected: edit its tags inline. Several: add a tag to all of them |
| `Backspace` | Remove one or more tags from a single image |
| `Delete` | Remove all tags from the selected images |
| `C` | Copy the selected images into one folder per tag (the originals aren't changed) |
| `F5` | Refresh |
| `Esc` | Back to the main menu. While editing tags inline: cancel without saving. While tags are being saved: cancel the save |

  

# Running the tests

	pip install -r requirements-dev.txt
	python -m pytest

About 70 tests check reading and writing tags in PNG and JPG files, searching, scanning folders and the tag cache, and what the image list shows. They take a few seconds, open no windows, and never touch your real data: they work on copies of the sample images, with a temporary tag cache and temporary settings (and fail if SortiFy's real settings change).

# Packaging the app for testers (Windows)

To let someone run SortiFy without installing Python, build a folder with `SortiFy.exe` in it:

	pip install -r requirements.txt pyinstaller
	powershell -ExecutionPolicy Bypass -File build.ps1

This writes `dist\SortiFy\` and zips it as `dist\SortiFy.zip` (about 45 MB). Send the zip: the tester unzips it anywhere and double-clicks `SortiFy.exe`.

- The exe isn't signed, so the first time Windows shows *"Windows protected your PC"*: click *More info* → *Run anyway*.
- Keep the whole folder together: `SortiFy.exe` needs the `_internal` folder next to it.
- Each tester gets their own tag cache (`%LOCALAPPDATA%\Sortify`), recent folders and window position.
- The sample images aren't included: send some from `dataset/` separately if needed.
- If something goes wrong, SortiFy says so and writes the details to `%LOCALAPPDATA%\Sortify\sortify.log`: ask the tester to send that file. Each session in it starts with the version (shown on the main menu, set in `version.py`: change it before building a new release).

New versions are published on the [Releases page](https://github.com/fuertesvic/sortify/releases) with the zip attached (`gh release create vX.Y.Z dist\SortiFy.zip --prerelease`).

# Development Log
some tasks for the future me:   
 
- [x] Code a basic metadata input/read, logic functionality and GUI implementation (done - 27th feb '25)
- [x] Allow the user to remove a single tag within an image (done - 6th march '25)  
- [x] Improve visual GUI -- Stop using TkInter and migrate to PyQt (done - 3rd dec '26)
- [x] Improve performance within a large dataset (done - 3rd dec '26)
- [x] Allow the user to open images from within the App (done - 4th dec '26)
- [x] Add keybindings (done - 4th dec '26)
- [x] Add inline editing of tags (done - 4th dec '26)  
- [x] Implement searching for images with multiple matching tags (done - 7th dec '26)
- [x] Allow searching for images with any of several tags (done - 7th dec '26)
- [x] Allow to the user to search within multiple folders at once (done - 7th dec '26)
- [x] Include subfolders in the search (done - 7th dec '26)   
- [x] Allow to create folders based on tags: copies, one folder per tag (done - 22nd dec '26)
- [ ] Make it compatible for other devices
- [ ] Show thumbnails, or a preview of the selected image next to the list
- [ ] Sort the list by clicking a column header (name in number order: 2 before 10)
- [ ] Add a tags panel: every tag in the folder or search with its number of images, click one to filter
- [ ] Rename or merge a tag across all images (e.g. `tag 2` into `tag2`)
- [ ] Suggest existing tags while typing one, to avoid near-duplicates
- [ ] Add a quick filter for untagged images
- [ ] Store tags as standard XMP keywords, so Windows Explorer and other photo apps can see and search them (existing tags would need converting once)


 # PYQT BRANCH
 - [x] Implement a model/view architecture for fast performance, and efficient view management, and not needing to open every image every time.
 - [x] Fix the bug so that every time that the model is created it duplicates the images
 - [x] Make the actual changes in the image metadata
 - [x] Allow multiple image formats (currently: 'PNG' and 'JPG')
 - [x] Implement multiple tags per image
 - [x] Implement image with specific tag search
 - [x] Implement Individual tag Deletion
 - [x] Make a "Select All" Button
 Merged into main (3rd dec '26)


# Steps to reproduce with example dataset  

Pokemon images in [this Kaggle dataset](https://www.kaggle.com/datasets/kvpratama/pokemon-images-dataset/data)  
1) Install requirements (Kaggle, Pillow, piexif, PyQt6):  

	pip install -r requirements.txt

2) Download and unzip dataset:  

	-kaggle datasets download -d kvpratama/pokemon-images-dataset  
	-unzip pokemon-images-dataset.zip -d dataset/  
    -rm pokemon-images-dataset.zip  
	-rm -r dataset/pokemon_jpg  
	-mv dataset/pokemon/pokemon/* dataset/pokemon  
	-rm -r dataset/pokemon/pokemon  


3) Sample dataset-- Get the first 100 images and discard the rest.  
    ./sample_dataset.sh

4) Run the app:  

	python main.py
