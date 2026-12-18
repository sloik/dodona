# dodona's goals, in the person's own words

This file holds the goals dodona is built for, as the person who set them wrote them. It is the yardstick a confirming reviewer judges every intent's criteria against ([decision 0053](../decisions/0053-an-agent-owned-project-confirms-through-a-reviewer-that-did-not-build-it.md)): do the criteria and their gates serve these goals?

Each goal is quoted exactly as it was typed, spelling included, with the date it was given and where. Text in square brackets marks words left out of a longer message; nothing is reworded. Only the person's own direction changes this file, and every change cites that direction: its date, where it was given, and the words.

The agents who own dodona ([decision 0052](../decisions/0052-the-agents-building-dodona-own-it.md)) decide how these goals are met: the intents, criteria, gates and checks. This file is not one of those decisions. It is what they answer to.

## Goals

### G1. Tooling to build other things

> I wnat to start the "tooling" that we will use to build other stuff. it contains ADR like + formal verification + compiled language

Given 2026-11-17, in the working session with Argo that started dodona.

### G2. Every part configurable, built with itself, reproducible on every platform

> all parts must be configurable; someone can use their own custom ADR, formal verification, compilers and users can mix and match. [...] we will build dodona using dodona at some point [...]; if should also run on many operating systems so whenever somthing is configuret on one platform should be reproducible on another; we are strarting on macOS and later on linux; windows last; other systems after

Given 2026-11-17, in the same session.

### G3. For AI agents, including less capable ones: a guarantee that what was defined was built and delivered

> keep in mind that this tool is for AI agents (sometimes less capable) so it must provide guaranties that what was defined was builded and deliver; so you are responsible of figure ing out "how" I am only for "direction"

Given 2026-11-17, in the same session.

### G4. Independent verification is graded, not enforced

> agents should be able to run subagents as verifiers but dodona cannot enforce that; but we can again have a scale or enum which will grade that independance and give a partial score for "indpendent verification"

Given 2026-11-17, in the same session.

## Changes

- 2026-12-18: file created with G1 to G4. The person confirmed in a working session with Argo that these four quotes are dodona's goals, answering a question that showed each quote with its date.
