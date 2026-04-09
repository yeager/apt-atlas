# APT Atlas Plan

## Goal
Build a useful web app for exploring Debian/Ubuntu package relationships, starting small but moving toward real package data and package ecosystem navigation.

## Current status
- FastAPI scaffold exists
- graph API exists
- browser UI exists
- import of `Packages` files exists
- search and section filter exist

## Milestones

### M1 - Real import foundation
- import real `Packages` files
- persist graph state
- support larger imports
- improve dependency coverage

### M2 - Exploration UX
- package search
- section/source filters
- better package details
- highlight incoming/outgoing dependency counts

### M3 - Debian vs Ubuntu
- separate source datasets
- switch/toggle in UI
- compare package presence and dependency patterns

### M4 - Bigger atlas view
- larger graph layouts
- clustering by section/family
- package ranking and quick-jump navigation

## Immediate next step
Improve dependency coverage and import more real packages so the graph becomes meaningfully connected.
