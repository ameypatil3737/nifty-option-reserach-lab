#!/bin/bash
cd /root/algo
source venv/bin/activate
python main.py >> /root/algo/algo.log 2>&1
