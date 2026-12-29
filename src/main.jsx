import React, { useRef, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  Mail,
  BookOpen,
  Settings,
  Search,
  Plus,
  Check,
  ChevronUp,
  ChevronDown,
  ChevronLeft,
  Ellipsis,
  Pencil,
  Copy,
  Sparkles,
  ShieldCheck,
  Wrench,
  Package,
  Ticket,
  RotateCcw,
  X,
  CheckCheck,
  Inbox,
  LoaderCircle,
  AlertCircle,
} from "lucide-react";
import "@fontsource-variable/inter/wght.css";
import "./style.css";
import { orders, ids, initial, pretty, label, fmtDate, policy } from "./data";

const storage = "ticketsense.v3";
const compact = () => window.matchMedia("(max-width: 800px)").matches;
const read = (key, fallback) => {
  try {
    return JSON.parse(sessionStorage.getItem(key)) ?? fallback;
  } catch {
    return fallback;
  }
};
const write = (key, value) => {
  try {
    sessionStorage.setItem(key, JSON.stringify(value));
  } catch {}
};
const auth = () => read("desk.auth", "");
const request = async (body, token = auth(), refresh = true) => {
  const response = await fetch("/api/desk", {
    method: body ? "POST" : "GET",
    headers: {
      "X-TicketSense-Client": "inbox",
      ...(token ? { Authorization: "Bearer " + token } : {}),
      ...(body ? { "Content-Type": "application/json" } : {}),
    },
    body: body ? JSON.stringify(body) : undefined,
    signal: AbortSignal.timeout(53000),
    cache: "no-store",
  });
  if (response.status === 401 && body && refresh) {
    write("desk.auth", "");
    await request(null, "", false);
    return request(body, "", false);
  }
  if (!response.ok) {
    const wait = Number(response.headers.get("Retry-After")) || 60;
    throw new Error(
      response.status === 429
        ? "Please try again in " +
            (wait < 60
              ? wait + " seconds."
              : Math.ceil(wait / 60) === 1
                ? "a minute."
                : Math.ceil(wait / 60) + " minutes.")
        : response.status === 422
          ? "Check your message and try again."
          : "Couldn’t reach the AI service. Your ticket is saved.",
    );
  }
  return response.json();
};
const Avatar = ({ t }) => (
  <span className={"avatar tone" + Math.max(0, ids.indexOf(t.order_id))}>
    {t.name
      .trim()
      .split(/\s+/)
      .slice(0, 2)
      .map((w) => w[0])
      .join("")
      .toUpperCase()}
  </span>
);
function IconButton({ icon: Icon, title, ...props }) {
  return (
    <button
      type="button"
      title={title}
      aria-label={title}
      className="icon"
      {...props}
    >
      <Icon size={20} />
    </button>
  );
}
function Brand() {
  return (
    <span className="brand">
      <img src="/ticket.svg" alt="" />
      TicketSense
    </span>
  );
}
function Dialog({ title, close, children, side }) {
  const box = useRef();
  useEffect(() => {
    const el = box.current;
    el.showModal();
    return () => el.close();
  }, []);
  return (
    <dialog
      ref={box}
      className={side ? "side" : ""}
      aria-label={title}
      onCancel={close}
      onClick={(e) => {
        if (e.target === box.current) close();
      }}
    >
      <div className="dialogBody">
        <div className="dialogTitle">
          <h2>{title}</h2>
          <IconButton title="Close" icon={X} onClick={close} />
        </div>
        {children}
      </div>
    </dialog>
  );
}
function Order({ t, drawer = false }) {
  const o = orders[t.order_id],
    i = ids.indexOf(t.order_id);
  const cancelled =
    t.order_cancelled ||
    (t.source === "Groq" && t.action === "CANCEL_ORDER" && t.verified);
  const timeline = o && [
    ["Order placed", o.order_date, true],
    ...(cancelled
      ? [["Cancelled", "2026-12-08", true]]
      : [
          ...(o.ship_date ? [["Shipped", o.ship_date, true]] : []),
          [
            o.delivery_date ? "Delivered" : "Expected delivery",
            o.delivery_date || o.eta,
            !!o.delivery_date,
          ],
        ]),
    ...(o.refund ? [["Refund processing", o.refund.initiated_on, true]] : []),
  ];
  return (
    <div className="details">
      {!drawer && <h2>Order details</h2>}
      {o ? (
        <>
          <div className="item">
            <div
              className="product"
              role="img"
              aria-label={o.item}
              style={{
                backgroundPosition:
                  (i % 3) * 50 + "% " + (i > 2 ? 100 : 0) + "%",
              }}
            />
            <div>
              <strong>{o.item}</strong>
              <span>₹{o.amount_inr.toLocaleString("en-IN")}</span>
            </div>
          </div>
          <dl className="info">
            <div>
              <dt>Order ID</dt>
              <dd>{t.order_id}</dd>
            </div>
            <div>
              <dt>Status</dt>
              <dd>
                <span className={"tag " + (cancelled ? "Review" : "Resolved")}>
                  {cancelled ? "Cancelled" : pretty(o.status)}
                </span>
              </dd>
            </div>
          </dl>
          <ol className="timeline">
            {timeline.map(([title, date, done]) => (
              <li key={title}>
                <span>
                  {done ? <Check size={13} strokeWidth={3.2} /> : null}
                </span>
                <strong>{title}</strong>
                <small>{fmtDate(date)}</small>
              </li>
            ))}
          </ol>
        </>
      ) : (
        <div className="emptyOrder">
          <Package size={26} />
          <p>No matching order. Ask for a valid Kartly order ID.</p>
        </div>
      )}
      <h2 className="ticketHeading">Ticket details</h2>
      <dl className="info ticketDetails">
        {[
          ["Intent", label[t.intent] || pretty(t.intent)],
          ["Confidence", t.confidence ? pretty(t.confidence) : "—"],
          ["Action", actionName[t.action] || "—"],
          [
            "Source",
            t.edited
              ? "Manual edit"
              : t.source === "Groq"
                ? "Live AI"
                : t.source,
          ],
        ].map(([name, value]) => (
          <div key={name}>
            <dt>{name}</dt>
            <dd>{value}</dd>
          </div>
        ))}
      </dl>
    </div>
  );
}
const examples = [
  [
    "Track order",
    "KRT-104801",
    "Where is my order KRT-104801? Can you check the delivery date?",
  ],
  [
    "Cancel order",
    "KRT-104802",
    "Please cancel my order KRT-104802 before it ships.",
  ],
  ["Request refund", "KRT-104806", "I'd like a refund for order KRT-104806."],
  [
    "Refund status",
    "KRT-104803",
    "Can you check the status of my refund for order KRT-104803?",
  ],
];
function NewTicket({ create }) {
  const [text, setText] = useState(""),
    [name, setName] = useState(""),
    [subject, setSubject] = useState("");
  const message = useRef(null);
  const idsInText = [
    ...new Set(text.toUpperCase().match(/\bKRT-\d{6}\b/g) || []),
  ];
  const order = idsInText.length === 1 && orders[idsInText[0]];
  function pick(id) {
    if (!id) return;
    setText((old) => {
      if (!old.trim()) return "Where is my order " + id + "?";
      if (idsInText.length === 1) return old.replace(/\bKRT-\d{6}\b/gi, id);
      return old.trimEnd() + " " + id;
    });
    message.current?.focus();
  }
  return (
    <form
      className="compose"
      onSubmit={(e) => {
        e.preventDefault();
        const msg = text.trim();
        if (!msg || msg.length > 2000) return;

        create(
          name.trim() || order?.customer || "Customer",
          subject.trim(),
          msg,
        );
      }}
    >
      <div className="caseOptions" aria-label="Example requests" role="group">
        {examples.map(([title, id, body]) => (
          <button
            type="button"
            key={id}
            aria-pressed={body === text}
            onClick={() => setText(body)}
          >
            {title}
          </button>
        ))}
      </div>
      <label>
        Customer message
        <textarea
          ref={message}
          value={text}
          onChange={(e) => setText(e.target.value)}
          maxLength="2000"
          rows="4"
          required
          placeholder="Write a request or try an example above"
        />
      </label>
      <label>
        Order <span className="optional">optional</span>
        <select
          value={order ? idsInText[0] : ""}
          onChange={(e) => pick(e.target.value)}
        >
          <option value="" disabled>
            Insert an order ID
          </option>
          {ids.map((id) => (
            <option key={id} value={id}>
              {id} · {orders[id].item} · {pretty(orders[id].status)}
            </option>
          ))}
        </select>
      </label>
      <details className="moreFields">
        <summary>Customer name and subject</summary>
        <label>
          Customer name
          <input
            maxLength="55"
            value={name}
            placeholder={order?.customer || "Customer"}
            onChange={(e) => setName(e.target.value)}
          />
        </label>
        <label>
          Subject
          <input
            maxLength="100"
            value={subject}
            placeholder="Generate from the ticket"
            onChange={(e) => setSubject(e.target.value)}
          />
        </label>
      </details>
      <p className="notice">
        Groq analyses the message using demo orders. Leave out private details.
      </p>
      {text.length > 2000 && (
        <p role="alert">Shorten the message to 2,000 characters.</p>
      )}
      <button
        className="primary wide"
        disabled={!text.trim() || text.length > 2000}
      >
        <Sparkles size={17} />
        Analyse with AI
      </button>
    </form>
  );
}
function SettingsPanel({ connection, reset, busy, lockWorkspace, retry }) {
  const [confirm, setConfirm] = useState(false);
  return (
    <>
      <h3 className="connection">
        <Sparkles size={18} />
        {connection.live
          ? "Live AI"
          : connection.status
            ? "AI unavailable"
            : "Checking AI…"}
      </h3>
      <p>
        {connection.live
          ? "GPT-OSS 20B identifies the request. GPT-OSS 120B checks the order and drafts a reply for eligible tickets."
          : "If the service is unavailable, you can still write and edit replies."}
      </p>
      {!connection.live && (
        <button className="outline" onClick={retry}>
          Check connection
        </button>
      )}
      {connection.owner && (
        <button className="outline" onClick={lockWorkspace}>
          Sign out of owner session
        </button>
      )}
      <h3 className="settingsTitle">Order desk</h3>
      <p>
        Demo orders use 8 December 2026 as today. Each analysis starts with the
        original order. Changes stay in this tab and no messages are sent.
      </p>
      <p>
        {confirm
          ? "Resetting clears your tickets, replies and drafts."
          : "Reset the inbox to start again."}
      </p>
      <div className="actions">
        <button
          className="outline"
          disabled={busy}
          onClick={() => (confirm ? reset() : setConfirm(true))}
        >
          <RotateCcw size={16} />
          {confirm ? "Confirm reset" : "Reset inbox"}
        </button>
        {confirm && (
          <button className="outline" onClick={() => setConfirm(false)}>
            Cancel
          </button>
        )}
      </div>
    </>
  );
}
const actionName = {
  SHARE_STATUS: "Share status",
  START_REFUND: "Refund eligible",
  CANCEL_ORDER: "Order cancelled",
  OFFER_RETURN: "Offer return",
  ESCALATE: "Human review",
  ASK_ORDER_ID: "Ask for order ID",
};
const failureMessage = (code) =>
  ({
    rate_limited:
      "The free AI limit has been reached. Please try again when it resets.",
    busy: "The desk is busy. Please try again in a moment.",
    timeout: "Analysis took too long. Try again or write a reply.",
    verification_failed:
      "The order check couldn’t confirm the draft. Review the ticket before replying.",
    multiple_orders: "Please include one order ID per message.",
    invalid_response: "The AI response was incomplete. Please try again.",
  })[code] || "AI is temporarily unavailable. Try again or write a reply.";
function Detail({
  t,
  update,
  step,
  canStep,
  open,
  back,
  notify,
  analyse,
  busy,
  locked,
}) {
  const [editing, setEditing] = useState(t.draft !== undefined),
    [text, setText] = useState(t.draft ?? t.reply),
    [copied, setCopied] = useState(false),
    [menu, setMenu] = useState(false);
  const menuRef = useRef(null),
    replyCard = useRef(null);
  useEffect(() => {
    if (busy) replyCard.current?.scrollIntoView({ block: "nearest" });
  }, [busy]);
  useEffect(() => {
    const click = (e) => {
      if (!menuRef.current?.contains(e.target)) setMenu(false);
    };
    const escape = (e) => {
      if (e.key === "Escape") setMenu(false);
    };
    window.addEventListener("pointerdown", click);
    window.addEventListener("keydown", escape);
    return () => {
      window.removeEventListener("pointerdown", click);
      window.removeEventListener("keydown", escape);
    };
  }, []);
  async function copy(value) {
    try {
      await navigator.clipboard.writeText(value);
      setCopied(true);
      setTimeout(() => setCopied(false), 1900);
    } catch {
      notify("Clipboard blocked. Select the reply to copy it.");
    }
  }
  function toggle() {
    const solved = t.status === "Resolved";
    update({
      status: solved ? t.prev || "Open" : "Resolved",
      prev: t.status,
      unread: false,
    });
    notify(solved ? "Ticket reopened" : "Ticket resolved locally");
  }
  return (
    <article className="detail">
      <div className="toolbar">
        <button className="back" onClick={back}>
          <ChevronLeft size={20} />
          Inbox
        </button>
        <span className="ticketNum">
          <Ticket size={19} />
          {t.id}
        </span>
        <button className="showOrder" onClick={() => open("Order details")}>
          <Package size={18} />
          Order details
        </button>
        <div className="navTools">
          <IconButton
            icon={ChevronUp}
            title="Previous ticket"
            onClick={() => step(-1)}
            disabled={!canStep(-1)}
          />
          <IconButton
            icon={ChevronDown}
            title="Next ticket"
            onClick={() => step(1)}
            disabled={!canStep(1)}
          />
          <div className="menuParent" ref={menuRef}>
            <IconButton
              icon={Ellipsis}
              title="More actions"
              aria-expanded={menu}
              onClick={() => setMenu(!menu)}
            />
            {menu && (
              <div className="menu">
                <button
                  onClick={() => {
                    update({
                      status: t.status === "Review" ? "Open" : "Review",
                    });
                    setMenu(false);
                  }}
                >
                  {t.status === "Review" ? "Move to open" : "Move to review"}
                </button>
                <button
                  onClick={() => {
                    update({ unread: !t.unread });
                    setMenu(false);
                  }}
                >
                  {t.unread ? "Mark as read" : "Mark as unread"}
                </button>
                <button
                  onClick={() => {
                    setMenu(false);
                    open("Order details");
                  }}
                >
                  View order details
                </button>
              </div>
            )}
          </div>
        </div>
      </div>
      <div className="body">
        <h1>{t.subject}</h1>
        <span className={"tag " + t.status}>{t.status}</span>
        <div className="sender">
          <Avatar t={t} />
          <div>
            <strong>{t.name}</strong>
            <small>{t.time}</small>
          </div>
        </div>
        <p className="message">{t.text}</p>
        <section
          className="reply"
          aria-live="polite"
          aria-busy={busy}
          ref={replyCard}
        >
          <div className="replyTitle">
            <Sparkles size={23} />
            <h2>
              {t.edited
                ? "Your reply"
                : t.reply || busy || editing
                  ? "Suggested reply"
                  : "AI assistant"}
            </h2>
            {!editing &&
              t.reply &&
              !busy &&
              (t.verified ? (
                <span className="verified">
                  <ShieldCheck size={16} />
                  Verified
                </span>
              ) : (
                <span className="manual">
                  {t.edited
                    ? "Edited"
                    : t.action === "ASK_ORDER_ID"
                      ? "Needs ID"
                      : "Review"}
                </span>
              ))}
          </div>
          {busy ? (
            <p className="busy" role="status">
              <LoaderCircle className="spin" size={20} />
              Analysing ticket…
            </p>
          ) : editing ? (
            <textarea
              aria-label="Edit reply"
              autoFocus
              rows="6"
              maxLength="2000"
              value={text}
              onChange={(e) => {
                setText(e.target.value);
                update({ draft: e.target.value });
              }}
            />
          ) : t.reply ? (
            <p>{t.reply}</p>
          ) : (
            !t.error && (
              <p className="promptHint">
                Check the order, apply Kartly’s policy and draft a reply for
                this customer.
              </p>
            )
          )}
          {t.error && !busy && (
            <div className="warn">
              <AlertCircle size={17} />
              {t.errorMessage || failureMessage(t.error)}
            </div>
          )}
          {!busy && !editing && !t.reply && (
            <div className="generate">
              <button
                className="primary"
                disabled={locked}
                onClick={() => analyse(t)}
              >
                <Sparkles size={17} />
                {t.error ? "Try again" : "Analyse with AI"}
              </button>
              <button
                className="composeLink"
                onClick={() => {
                  setText("");
                  setEditing(true);
                }}
              >
                Write reply
              </button>
            </div>
          )}
          {editing ? (
            <div className="actions">
              <button
                className="outline"
                onClick={() => {
                  update({ draft: undefined });
                  setEditing(false);
                }}
              >
                Cancel
              </button>
              <button
                className="primary"
                disabled={!text.trim()}
                onClick={() => {
                  update(
                    text.trim() !== t.reply
                      ? {
                          reply: text.trim(),
                          verified: false,
                          edited: true,
                          draft: undefined,
                        }
                      : { draft: undefined },
                  );
                  setEditing(false);
                }}
              >
                <Check size={17} />
                Save reply
              </button>
            </div>
          ) : (
            !busy &&
            !!t.reply && (
              <div className="actions">
                <button
                  className="outline"
                  disabled={busy}
                  onClick={() => {
                    setText(t.reply);
                    setEditing(true);
                  }}
                >
                  <Pencil size={16} />
                  Edit
                </button>
                <button
                  className="outline"
                  onClick={() => copy(t.reply)}
                  disabled={!t.reply || busy}
                >
                  {copied ? <CheckCheck size={17} /> : <Copy size={16} />}
                  {copied ? "Copied" : "Copy"}
                </button>
                <button
                  className="primary"
                  disabled={busy || !t.reply}
                  onClick={toggle}
                >
                  {t.status === "Resolved" ? (
                    <RotateCcw size={17} />
                  ) : (
                    <Check size={18} strokeWidth={2.5} />
                  )}
                  {t.status === "Resolved" ? "Reopen ticket" : "Resolve ticket"}
                </button>
              </div>
            )
          )}
        </section>
        {!busy && t.order_cancelled && t.needs_human && (
          <p className="warn">
            The cancellation succeeded. Review the customer reply before closing
            this ticket.
          </p>
        )}
        {!busy && t.intent && (
          <div className="outcome">
            <span>{label[t.intent] || pretty(t.intent)}</span>
            <span>{actionName[t.action] || pretty(t.action)}</span>
          </div>
        )}
        {!busy && t.activity.length > 0 && (
          <details className="activity">
            <summary>
              <Wrench size={19} />
              Agent activity
              <ChevronDown size={20} />
            </summary>
            <ol>
              {t.activity.map((a, i) => (
                <li key={i}>{a}</li>
              ))}
              {t.edited && t.request_id && (
                <li>
                  A manual edit replaced the suggested reply. Check the wording
                  before use.
                </li>
              )}
            </ol>
            {t.request_id && <small>Request {t.request_id}</small>}
          </details>
        )}
        {!busy && t.reply && (
          <div className="source">
            <span>
              {t.edited
                ? "Manual edit"
                : t.source === "Groq"
                  ? "Live AI · Groq"
                  : "Manual reply"}
            </span>
            <button
              disabled={locked || editing}
              onClick={() => (t.edited ? open("Replace reply?") : analyse(t))}
            >
              <Sparkles size={15} />
              {t.error ? "Try again" : "Analyse again"}
            </button>
          </div>
        )}
        <div className="mobileActions">
          <button
            onClick={() =>
              update({ status: t.status === "Review" ? "Open" : "Review" })
            }
          >
            {t.status === "Review" ? "Move to open" : "Move to review"}
          </button>
        </div>
      </div>
    </article>
  );
}
function App() {
  const [rows, setRows] = useState(() => read(storage, initial)),
    [selected, select] = useState(rows[0].id),
    [show, setShow] = useState(false),
    [tab, setTab] = useState("All"),
    [filter, setFilter] = useState(""),
    [dialog, setDialog] = useState(null),
    [connection, setConnection] = useState({}),
    [busy, setBusy] = useState(""),
    [toast, setToast] = useState("");
  const timeout = useRef(),
    search = useRef();
  const notify = (value) => {
    clearTimeout(timeout.current);
    setToast(value);
    timeout.current = setTimeout(() => setToast(""), 2800);
  };
  const update = (id, patch) =>
    setRows((old) => old.map((t) => (t.id === id ? { ...t, ...patch } : t)));
  async function lockWorkspace() {
    try {
      const response = await fetch("/api/desk?logout=1", {
        method: "POST",
        headers: { "X-TicketSense-Lock": "1" },
        cache: "no-store",
        signal: AbortSignal.timeout(10000),
      });
      if (!response.ok) throw Error();
      write("desk.auth", "");
      await connect("");
      notify("Signed out of owner session");
    } catch {
      notify("Could not sign out. Check your connection.");
    }
  }
  async function connect(token = auth()) {
    try {
      let state = await request(null, token);
      if (token && !state.owner) {
        write("desk.auth", "");
        state = await request(null, "");
      }
      setConnection(state);
      return state;
    } catch {
      setConnection({ status: "offline", live: false });
    }
  }
  const ready = useRef(null);
  useEffect(() => {
    ready.current = connect();
  }, []);
  useEffect(() => {
    write(storage, rows);
  }, [rows]);
  const filtered = rows.filter(
    (t) =>
      (tab === "All" || t.status === tab) &&
      [t.name, t.id, t.subject, t.text, t.order_id, orders[t.order_id]?.item]
        .join(" ")
        .toLowerCase()
        .includes(filter.trim().toLowerCase()),
  );
  const active = filtered.find((t) => t.id === selected) || filtered[0],
    index = filtered.indexOf(active);
  const choose = (t) => {
    select(t.id);
    update(t.id, { unread: false });
    setShow(true);
  };
  const goInbox = () => {
    setShow(false);
    setTab("All");
    setFilter("");
  };
  useEffect(() => {
    const key = (e) => {
      if (dialog || ["INPUT", "TEXTAREA", "SELECT"].includes(e.target.tagName))
        return;
      if (e.key === "/" && !e.metaKey && !e.ctrlKey) {
        e.preventDefault();
        setShow(false);
        requestAnimationFrame(() => search.current?.focus());
      }
      if (e.key === "Escape" && compact()) setShow(false);
    };
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, [dialog]);
  async function analyse(t) {
    if (busy) return;
    setBusy(t.id);
    try {
      await ready.current;
      const result = await request({ ticket_id: t.id, text: t.text });
      if (!Array.isArray(result.activity) || !result.reply)
        throw Error("No usable answer. Review the ticket manually.");
      setConnection((old) => ({ ...old, status: "ok", live: true }));
      if (
        result.error &&
        !["verification_failed", "multiple_orders"].includes(result.error)
      ) {
        update(t.id, {
          status: "Review",
          verified: false,
          order_cancelled: !!result.order_cancelled || t.order_cancelled,
          error: result.error,
          errorMessage: "",
        });
        if (t.edited) notify("Analysis failed. Your edit has been kept.");
        return;
      }
      if (t.edited && result.error) {
        update(t.id, {
          status: "Review",
          error: result.error,
          order_cancelled: !!result.order_cancelled || t.order_cancelled,
          verified: false,
        });
        notify("Analysis failed. Your edit has been kept.");
        return;
      }
      update(t.id, {
        ...result,
        order_cancelled:
          !!result.order_cancelled ||
          (result.verified && result.action === "CANCEL_ORDER"),
        subject: t.autoSubject
          ? result.intent === "OTHER"
            ? "Customer enquiry"
            : label[result.intent] || pretty(result.intent)
          : t.subject,
        errorMessage: "",
        edited: false,
        status: result.needs_human ? "Review" : "Open",
        source: "Groq",
      });
    } catch (e) {
      const msg =
        e.name === "TimeoutError"
          ? "Analysis timed out. Try again."
          : e instanceof TypeError
            ? "Check your connection and try again."
            : e.message;
      update(t.id, {
        error: "Unavailable",
        errorMessage: msg,
        status: "Review",
        verified: false,
      });
    } finally {
      setBusy("");
    }
  }
  function create(name, subject, text) {
    const id =
      "TS-" + (Math.max(...rows.map((t) => Number(t.id.slice(3)))) + 1);
    const matched = [
      ...new Set(text.toUpperCase().match(/\bKRT-\d{6}\b/g) || []),
    ];
    const t = {
      id,
      name,
      subject: subject || "New customer request",
      autoSubject: !subject,
      text,
      order_id: matched.length === 1 && orders[matched[0]] ? matched[0] : null,
      time: new Date().toLocaleTimeString("en-US", {
        hour: "numeric",
        minute: "2-digit",
      }),
      reply: "",
      status: "Open",
      source: "Inbox",
      activity: [],
    };
    setRows((prev) => [t, ...prev]);
    goInbox();
    select(id);
    setDialog(null);
    setShow(true);
    analyse(t);
  }
  function reset() {
    setRows(initial);
    select(initial[0].id);
    goInbox();
    setDialog(null);
    notify("Inbox restored");
  }
  return (
    <main
      aria-label="Kartly support workspace"
      className={"layout " + (show && active ? "reading" : "")}
    >
      <nav className="rail">
        <Brand />
        <button className="current" onClick={goInbox}>
          <Mail />
          Inbox
        </button>
        <button onClick={() => setDialog("Policy book")}>
          <BookOpen />
          Book
        </button>
        <button onClick={() => setDialog("Settings")}>
          <Settings />
          Settings
        </button>
        <button
          className="profile"
          title="Workspace settings"
          onClick={() => setDialog("Settings")}
        >
          KR
        </button>
      </nav>
      <aside className="inbox" aria-label="Ticket inbox">
        <div className="mobileTop">
          <Brand />
          {connection.live && (
            <span className="aiReady">
              <span />
              AI ready
            </span>
          )}
          <div>
            <IconButton
              title="Policy book"
              icon={BookOpen}
              onClick={() => setDialog("Policy book")}
            />
            <IconButton
              title="Settings"
              icon={Settings}
              onClick={() => setDialog("Settings")}
            />
          </div>
        </div>
        <header>
          <div className="heading">
            <h1>Inbox</h1>
            <button
              className="new primary"
              title="New ticket"
              aria-label="New ticket"
              onClick={() => setDialog("New ticket")}
              disabled={!!busy}
            >
              <Plus size={18} /> New ticket
            </button>
          </div>
          <label className="search">
            <Search size={18} />
            <input
              aria-label="Search tickets"
              placeholder="Search tickets…"
              ref={search}
              value={filter}
              onChange={(e) => setFilter(e.target.value)}
            />
            {filter && (
              <IconButton
                title="Clear search"
                icon={X}
                onClick={() => setFilter("")}
              />
            )}
          </label>
          <div className="tabs">
            {["All", "Review", "Resolved"].map((k) => (
              <button
                key={k}
                aria-pressed={tab === k}
                onClick={() => {
                  setTab(k);
                  setShow(false);
                }}
              >
                {k}
              </button>
            ))}
          </div>
        </header>
        <div className="rows">
          {filtered.map((t) => (
            <button
              key={t.id}
              aria-current={t === active}
              className="row"
              onClick={() => choose(t)}
            >
              <Avatar t={t} />
              <div>
                <span className="rowname">
                  <strong>{t.name}</strong>
                  <time>{t.time}</time>
                </span>
                <b>
                  {t.unread && <i />}
                  {t.subject}
                </b>
                <span className="preview">{t.text}</span>
              </div>
            </button>
          ))}
          {!active && (
            <div className="empty">
              <Inbox size={28} />
              <h3>No tickets found</h3>
              <button onClick={goInbox}>Show all tickets</button>
            </div>
          )}
        </div>
      </aside>
      {active ? (
        <>
          <Detail
            key={active.id}
            t={active}
            step={(d) => choose(filtered[index + d])}
            canStep={(d) => !!filtered[index + d]}
            update={(p) => update(active.id, p)}
            back={() => setShow(false)}
            open={setDialog}
            notify={notify}
            busy={busy === active.id}
            locked={!!busy}
            analyse={analyse}
          />
          <aside
            className="context"
            aria-label="Order and ticket details"
            tabIndex={0}
          >
            <Order t={active} />
          </aside>
        </>
      ) : (
        <section className="noTicket">
          <Search size={36} />
          <h2>No matching tickets</h2>
          <p>Try another name, order ID or keyword.</p>
        </section>
      )}
      {dialog && (
        <Dialog
          title={dialog}
          side={dialog === "Order details"}
          close={() => setDialog(null)}
        >
          {dialog === "Order details" && active && <Order t={active} drawer />}
          {dialog === "New ticket" && <NewTicket create={create} />}
          {dialog === "Replace reply?" && active && (
            <>
              <p>
                Analysing again will replace your saved edit with a new
                suggestion. The current reply will stay if the service is
                unavailable.
              </p>
              <div className="actions">
                <button className="outline" onClick={() => setDialog(null)}>
                  Keep edit
                </button>
                <button
                  className="primary"
                  onClick={() => {
                    setDialog(null);
                    analyse(active);
                  }}
                >
                  Analyse again
                </button>
              </div>
            </>
          )}
          {dialog === "Policy book" && (
            <div className="book">
              {policy.map(([k, v]) => (
                <section key={k}>
                  <h3>{k}</h3>
                  <p>{v}</p>
                </section>
              ))}
            </div>
          )}
          {dialog === "Settings" && (
            <SettingsPanel
              connection={connection}
              retry={() => connect()}
              lockWorkspace={lockWorkspace}
              reset={reset}
              busy={!!busy}
            />
          )}
        </Dialog>
      )}
      <div role="status" className={"toast " + (toast ? "visible" : "")}>
        {toast}
      </div>
    </main>
  );
}
createRoot(document.getElementById("root")).render(<App />);
