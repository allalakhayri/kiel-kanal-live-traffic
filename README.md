# Kiel Canal Vessel Tracking & Intelligence Platform

A real-time maritime intelligence platform that tracks AIS vessel positions across the Kiel Canal, detects canal entries, estimates arrival times (ETAs), and monitors lock waiting times at Brunsbüttel and Kiel-Holtenau.

## Overview

The platform streams live AIS (Automatic Identification System) ship positions into Apache Kafka, where a Kotlin-based Kafka Streams application processes vessel movements and detects important maritime events.

Processed geospatial data is stored in PostgreSQL with PostGIS and exposed through a Spring Boot REST API, powering a live vessel-tracking map.

An AI-powered assistant built with Spring AI enables natural-language queries about vessel positions, canal traffic, and lock waiting times through tool calls to the backend API.

## Key Features

- **Real-Time AIS Processing:** Ingests and processes live vessel positions through Apache Kafka.
- **Canal Entry Detection:** Identifies vessels entering the Kiel Canal.
- **ETA Estimation:** Calculates estimated arrival times for vessels.
- **Lock Waiting-Time Monitoring:** Tracks vessel queues and estimates waiting times at Brunsbüttel and Kiel-Holtenau.
- **Geospatial Data Management:** Stores and queries vessel positions using PostgreSQL with PostGIS.
- **Live Vessel Tracking:** Provides real-time vessel positions through a Spring Boot API and interactive map.
- **AI Maritime Assistant:** Uses Spring AI tool calling to answer natural-language questions such as "Which ships are waiting at Brunsbüttel?"

## Architecture

```mermaid
flowchart TD
    A[Live AIS Data] --> B[Apache Kafka]
    B --> C[Kotlin Kafka Streams]
    C --> D[Event Detection & ETA]
    D --> E[(PostgreSQL + PostGIS)]
    E --> F[Spring Boot REST API]
    F --> G[Live Vessel Map]
    F --> H[Spring AI Assistant]
    H --> I[Natural Language Queries]
```
