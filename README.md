# sortify
 
 --- WORK IN PROGRESS --- 

Desktop app used to manage, sort and classify locally stored images.
It works with PNG and JPG images. Tags are stored in the image's own metadata: a `keywords` text chunk for PNG ([PngInfo](https://pillow.readthedocs.io/en/stable/_modules/PIL/PngImagePlugin.html) from Pillow) and the EXIF `UserComment` field for JPG (`piexif`).

It has a GUI which allows the user to:  

·Navigate a folder and view metadata tags  
·Select one/multiple file(s) in the folder and add a tag.  
·Select all files in the folder to perform a further action  
·Remove a specific tag from a single image  
·Remove all tags from the selected image(s)  
·Search in a specific folder for image(s) containing a specific tag.  

The user can define tags and add then to img metadata and then perform actions such as searching all images with a specific tag.  

  

# Development Log
 some tasks for the future me:   
 
- [x] Code a basic metadata input/read, logic functionality and GUI implementation (done - 27th feb '25)
- [x] Allow the user to remove a single tag within an image (done - 6th march)  
- [x] Improve visual GUI -- Stop using TkInter and migrate to PyQt (done - 3rd dec '26)
- [ ] Implement searching for images with multiple matching tags
- [ ] Allow to the user to work within multiple folders at once & creating new folders based on tags  
- [ ] Improve performance within a large dataset  
- [ ] Add keybindings   
- [ ] Add Image recogtnition to automatically add tags to images.  
 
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
