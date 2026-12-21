# Datasets for Machine Learning

A dataset is a structured collection of data organized and stored together for analysis or processing. This could be a collection of images, financial data, weather data, text conversations,  etc. 

## Annotation  
Often (but not always) datasets contain extra pieces of metadata. For each 'sample of data' there is also another piece of 'processed' data associated with that sample. This could be a label,context or desired result. For machine learning applications this enables a system to learn by itself how to process an arbitrary sample when given only data. Building These datasets is a laborious and costly process that usually involves human processing of large amounts of data.

The [Coco (Comum objects in context)](https://cocodataset.org/#explore) dataset for example contains  123287 carefully annotated images for computer vision applications. The [Mnist](https://www.kaggle.com/datasets/avnishnish/mnist-original) dataset contains 70000 small images of handwritten digits associated with their numerical representation. The [Open Assistant](https://huggingface.co/datasets/OpenAssistant/oasst2) dataset contains 129000 chat interactions between an arbitrary user and an assistant chatbot. 

## Dataset Destilation 
As datasets become larger and more complex, training on the full dataset can become computationally expensive and time-consuming. Dataset distillation provides a method for reducing the processing needs of the training process while retaining critical information.

An easy example would be to resize all the images in an image dataset, note how sample number 10 of the MNIST dataset can still be recognized when resized from 28x28 pixels to 8x8 pixels, however, it's much easier to process just 64 pixels compared 784:
    
<center><img alt="MNIST_28x28.png Pixels are numbered from 0 to 27" src="/study_cards/Machine%20Learning/images/MNIST_28x28.png"></center>
<center><img alt="MNIST_8x8.png Pixels are numbered from 0 to 7" src="/study_cards/Machine%20Learning/images/MNIST_8x8.png"></center>

### Distillation on Large Language Models
For text-generation we could simply ask a larger text-generation model to generate the dataset to train another text-generation model, removing errors and unwanted behaviour, or have the new dataset focused on a specific task. 

Sources:
https://www.databricks.com/blog/what-is-dataset
https://www.skyengine.ai/blog/what-is-dataset-distillation
https://snorkel.ai/blog/llm-distillation-demystified-a-complete-guide/
