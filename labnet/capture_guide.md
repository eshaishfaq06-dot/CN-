# Isolated Lab Packet-Capture and Transport Inspection Guide

This guide documents safe, controlled commands for capturing genuine `.pcap` files, `ss` socket diagnostics, and `nstat` kernel counters inside the isolated Linux network namespaces created by `labnet/setup.sh`.

> **Safety notice:** Run these commands **only** inside the isolated `cn-client` and `cn-server` namespaces (`10.20.0.1/24` and `10.20.0.2/24`). Never run load or security experiments against any production or university network.

## 1. Set Up Isolated Lab Network

```bash
sudo bash labnet/setup.sh
```

## 2. Capture Packet Traces (PCAP)

Start `tcpdump` inside `cn-server` before starting the server and load generator:

```bash
sudo ip netns exec cn-server tcpdump -i eth0 -w D3_Experiment_Data/pcaps/exam_capture.pcap tcp port 5000 or tcp port 5001
```

## 3. Capture Kernel Socket & Counter Snapshots

Before and after an experiment run:

```bash
sudo ip netns exec cn-server nstat -az > D3_Experiment_Data/counters/nstat_before.txt
sudo ip netns exec cn-server ss -s > D3_Experiment_Data/counters/ss_summary_before.txt
```

During the run (e.g., E2 burst, E4 TIME_WAIT, E6 mobile profile, E8 TCP_NODELAY):

```bash
sudo ip netns exec cn-server ss -tinp state established > D3_Experiment_Data/counters/ss_established.txt
sudo ip netns exec cn-client ss -tan state time-wait > D3_Experiment_Data/counters/ss_time_wait.txt
```

After the run:

```bash
sudo ip netns exec cn-server nstat -a > D3_Experiment_Data/counters/nstat_after.txt
sudo ip netns exec cn-server ss -s > D3_Experiment_Data/counters/ss_summary_after.txt
```

## 4. Apply Heterogeneous Network Profiles (E6 / E8)

- **Campus lab:** `sudo bash labnet/apply_netem.sh 2 0`
- **Hostel/broadband:** `sudo bash labnet/apply_netem.sh 15 0.1`
- **Mobile data (50–60 ms one-way delay, 2% loss):** `sudo bash labnet/apply_netem.sh 60 2`

## 5. Clean Up

```bash
sudo bash labnet/cleanup.sh
```
