#!/bin/bash
cd $WORK
tee -a requests.jsonl | "$@" | tee -a responses.jsonl
