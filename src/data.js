import orders from "../ticketsense/orders.json";
export { orders };
export const ids = Object.keys(orders);
export const initial = [
  [
    "10:24 AM",
    "Where is my order?",
    "Hi, I wanted to check the status of my order KRT-104801. It was supposed to be delivered by today, but I haven’t received it yet.",
    "Open",
  ],
  [
    "9:46 AM",
    "Cancel my order",
    "I’d like to cancel my order KRT-104802 before it ships. Can you help?",
    "Open",
  ],
  [
    "9:15 AM",
    "Refund status",
    "It’s been two days since my return was processed for KRT-104803. Could you check the refund status?",
    "Open",
  ],
  [
    "Yesterday",
    "Wrong item received",
    "I received a different model from the watch I ordered. Can you arrange a replacement for KRT-104804?",
    "Review",
  ],
  [
    "Yesterday",
    "Change delivery address",
    "Can you update the delivery address for KRT-104805? I’ve moved since I placed the order.",
    "Review",
  ],
  [
    "Yesterday",
    "Request a refund",
    "The desk lamp I ordered doesn’t fit. Can I get a refund for KRT-104806?",
    "Open",
  ],
].map(([time, subject, text, status], i) => ({
  id: "TS-" + (1048 - i),
  name: orders[ids[i]].customer,
  order_id: ids[i],
  time,
  subject,
  text,
  status,
  reply: "",
  source: "Inbox",
  verified: false,
  unread: i > 0 && i < 5,
  activity: [],
}));
export const pretty = (str) =>
  str
    ? str.charAt(0).toUpperCase() +
      str.slice(1).replaceAll("_", " ").toLowerCase()
    : "Unassigned";
export const label = {
  track_order: "Order status",
  track_refund: "Refund status",
  get_refund: "Refund request",
  OTHER: "Other",
};
export const fmtDate = (iso) =>
  iso &&
  new Date(iso + "T12:00:00Z").toLocaleDateString("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
    timeZone: "UTC",
  });
export const policy = [
  [
    "Cancellations",
    "Placed and packed orders can be cancelled free of charge. Once an order has shipped, offer a return instead.",
  ],
  [
    "Returns",
    "Items are eligible for return within seven days of delivery. Older requests need a specialist.",
  ],
  [
    "Refunds",
    "A delivered order worth up to ₹5,000 qualifies within seven days if it has no existing refund. Otherwise, check the current refund or refer the case.",
  ],
  [
    "Cancelled orders",
    "Refunds go back to the original payment method in five to seven days.",
  ],
  [
    "Delivery",
    "Standard delivery takes three to six days after an order is placed. An estimate is never a guaranteed delivery date.",
  ],
];
