export const PERIOD_SCHEDULE = [
  { periodNumber: 1, label: "P1", time: "08:30 - 09:10", isCep: false },
  { periodNumber: 2, label: "P2", time: "09:10 - 09:50", isCep: false },
  { periodNumber: 3, label: "P3", time: "09:50 - 10:30", isCep: false },
  { periodNumber: 4, label: "P4", time: "10:40 - 11:20", isCep: false },
  { periodNumber: 5, label: "P5", time: "11:20 - 12:00", isCep: false },
  { periodNumber: 6, label: "P6", time: "12:00 - 12:40", isCep: false },
  { periodNumber: 7, label: "P7", time: "12:40 - 01:20", isCep: false },
  { periodNumber: 8, label: "P8", time: "01:50 - 02:30", isCep: false },
  { periodNumber: 9, label: "P9", time: "02:30 - 03:10", isCep: false },
  { periodNumber: 10, label: "P10", time: "03:20 - 04:00", isCep: true },
  { periodNumber: 11, label: "P11", time: "04:00 - 04:40", isCep: true },
];

export const BREAK_AFTER_PERIOD = {
  3: "Morning Break: 10:30 – 10:40",
  7: "Lunch Break: 01:20 – 01:50",
  9: "Afternoon Break: 03:10 – 03:20",
};

export function getPeriodInfo(periodNumber) {
  return (
    PERIOD_SCHEDULE.find((p) => p.periodNumber === Number(periodNumber)) || {
      periodNumber: Number(periodNumber),
      label: `P${periodNumber}`,
      time: "",
      isCep: Number(periodNumber) >= 10,
    }
  );
}
