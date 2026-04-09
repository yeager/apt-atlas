# APT Atlas Design

## Product shape
APT Atlas is a local-first web app for exploring package ecosystems.

## Core screens
1. Atlas view
- graph canvas
- package search
- filters
- package detail pane

2. Import view
- upload Debian/Ubuntu `Packages` files
- pick source label
- import summary

3. Compare mode (later)
- Debian vs Ubuntu dataset toggle
- package present/missing state

## Design principles
- useful before pretty
- local and fast
- graph should support discovery, not just look cool
- details pane must always answer: what is this package, what does it depend on, who depends on it

## Data model direction
- nodes = packages
- edges = dependency links
- metadata = section, source, description, version

## Constraints
- no huge frontend framework needed yet
- backend stays simple
- import needs to handle real `Packages` text robustly
