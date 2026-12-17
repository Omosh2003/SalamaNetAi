"""Learning-centre content. Plain data so it is easy to review and edit.

Guidance is general and avoids provider-specific phone numbers that may change.
"""
CATEGORIES = [
    ("awareness", "Cybersecurity awareness", "bi-shield-check"),
    ("phishing", "Phishing", "bi-hook"),
    ("fraud", "Online fraud", "bi-exclamation-diamond"),
    ("passwords", "Password security", "bi-key"),
    ("social", "Social engineering", "bi-people"),
    ("mobile-money", "Mobile money safety", "bi-phone"),
    ("identity", "Identity theft", "bi-person-badge"),
    ("privacy", "Safe browsing and privacy", "bi-eye-slash"),
    ("responsible-ai", "Responsible AI and security", "bi-cpu"),
    ("practical", "Practical tips", "bi-lightbulb"),
]
CATEGORY_MAP = {k: (label, icon) for k, label, icon in CATEGORIES}

ARTICLES = [
    {"slug": "cybersecurity-basics", "category": "awareness", "minutes": 4, "title": "Cybersecurity basics everyone needs",
     "summary": "Five habits that stop most everyday attacks, with no special tools.",
     "intro": "Most successful attacks do not break clever technology. They persuade a person to hand over access. These habits close the most common gaps.",
     "sections": [
         ("Keep what you use up to date", ["Install updates for your phone, computer, browser and apps. Updates fix weaknesses attackers already know how to use.", "Turn on automatic updates where you can."]),
         ("Protect your accounts", ["Use a different password for every important account and turn on multi-factor authentication (MFA).", "Your email account is the key to all the others, so protect it first."]),
         ("Slow down on anything urgent", ["Pressure is the attacker's main tool. Real organisations rarely demand an immediate payment or code."]),
         ("Back up what matters", ["Keep a second copy of important files somewhere that is not always connected to your device."]),
         ("Know who to tell", ["If something looks wrong, tell your IT contact, bank or provider early. Quick reports limit the damage."]),
     ],
     "flags": [], "actions": ["Turn on MFA for your email today.", "Check that automatic updates are on.", "Save the official contact details of your bank and mobile-money provider."]},

    {"slug": "spot-phishing", "category": "phishing", "minutes": 5, "title": "How to spot a phishing message",
     "summary": "Phishing imitates a trusted sender to steal logins, codes or money. These are the signs.",
     "intro": "Phishing arrives by email, SMS, WhatsApp and social media. It is convincing because it copies real logos and wording, so look at behaviour, not appearance.",
     "sections": [
         ("What phishing wants", ["A password or one-time code, a payment, or a click that installs something harmful."]),
         ("How to check", ["Look at the sender address, not just the display name.", "Ask whether you were expecting this message at all.", "Do not use contact details or links inside the message. Find the organisation's number or site yourself."]),
     ],
     "flags": ["Urgent threats such as account closure or legal action", "A request for a PIN, password or OTP", "A link that does not match the organisation's real domain", "Unexpected attachments", "Generic greeting, odd spelling or an unfamiliar sender", "An offer that seems too good to be true"],
     "actions": ["Do not click or reply.", "Report it to the organisation being imitated.", "Delete the message.", "If you entered details, change that password immediately."]},

    {"slug": "read-a-link", "category": "phishing", "minutes": 4, "title": "Read a link before you tap it",
     "summary": "Learn which part of a web address tells you who really owns the site.",
     "intro": "The owner of a site is shown by the registered domain, which sits just before the first single slash. Everything before it is just a label that anyone can invent.",
     "sections": [
         ("Find the real domain", ["In https://secure.mybank.com.verify-login.example/start the real domain is verify-login.example, not mybank.com.", "Read the address from the slash backwards: the last two parts before the slash are what count."]),
         ("Tricks to watch for", ["Look-alike spelling, such as a swapped or extra letter.", "Shortened links hide the destination. Expand them with a trusted preview tool before opening.", "Addresses made of numbers (an IP address) are unusual for genuine services.", "Words like login, verify, secure or claim are common bait, though they also appear on genuine sites."]),
         ("HTTPS is not a trust badge", ["The padlock only means the connection is encrypted. Scam sites can have it too."]),
     ],
     "flags": ["A long hostname with many hyphens", "A shortened link in an unexpected message", "A domain that is almost, but not quite, the real one"],
     "actions": ["Type the address yourself or use your saved bookmark.", "Paste any doubtful link into the URL scanner. It reads the text only and never visits the site."]},

    {"slug": "mobile-money-safety", "category": "mobile-money", "minutes": 5, "title": "Staying safe with mobile money",
     "summary": "The most common mobile-money scams and the rules that defeat them.",
     "intro": "Mobile-money fraud works because money moves fast and payments are hard to reverse. Most scams need you to act before you think.",
     "sections": [
         ("Rules that block most scams", ["Never share your PIN or an OTP with anyone, including someone who says they work for your provider.", "Your provider's genuine messages come from its official sender. A call or text from an ordinary number asking for a code is not genuine.", "Check the name shown on the confirmation screen before you approve a transfer."]),
         ("Common scams", ["Wrong-number or reversal requests: someone says they sent you money by mistake and asks you to send it back. Check your balance and the original transaction message yourself.", "Fake prize or promotion: you are told you won, but must pay a fee to claim it.", "Fake agent or customer-care calls that ask you to dial a code or read out a message.", "Fake loan or job offers that ask for a registration fee first."]),
         ("If something goes wrong", ["Contact your provider through its official channel straight away and ask about reversing or blocking the transaction.", "Keep the transaction messages as evidence."]),
     ],
     "flags": ["Anyone asking for your PIN or OTP", "A fee to receive a prize, loan or job", "Pressure to act within minutes", "A request to dial a code you do not recognise"],
     "actions": ["Report the number to your provider.", "Record an incident here so you have a dated note of what happened."]},

    {"slug": "fake-jobs-and-scholarships", "category": "fraud", "minutes": 5, "title": "Fake jobs and scholarship scams",
     "summary": "Scammers prey on hope. These offers look official but follow a pattern.",
     "intro": "Fake recruitment and scholarship notices spread fast on WhatsApp, Facebook and email, often using the name of a real company or university.",
     "sections": [
         ("What they usually do", ["Ask you to pay an application, training, uniform or visa fee.", "Move the conversation to WhatsApp or Telegram and use a free email address instead of an official one.", "Offer a job or award without any interview or application you made."]),
         ("How to verify", ["Find the organisation's own website and contact them using details you looked up, not those in the notice.", "Genuine employers and scholarship funds do not charge you to be considered.", "Search the exact wording of the offer along with the word scam."]),
     ],
     "flags": ["Payment before an interview or award", "Personal email or chat-app contact only", "Vague role or unusually high pay", "Request for ID documents or bank details early on"],
     "actions": ["Do not pay or send ID documents.", "Report the post to the platform.", "Warn friends who shared it."]},

    {"slug": "whatsapp-and-sms-scams", "category": "fraud", "minutes": 4, "title": "WhatsApp and SMS scams",
     "summary": "Hijacked accounts, fake family emergencies and prize messages, and how to respond.",
     "intro": "Messaging scams feel personal because they arrive in the same place as messages from people you know.",
     "sections": [
         ("Patterns to know", ["A contact suddenly asks for money or a code. Their account may have been taken over. Phone them to check.", "A message says you won a prize or are owed a refund and sends you a link.", "A stranger sends a verification code and asks you to forward it. That code would let them take over your WhatsApp account."]),
         ("Protect your account", ["Turn on two-step verification in WhatsApp.", "Never share the six-digit code with anyone.", "Check linked devices regularly and log out any you do not recognise."]),
     ],
     "flags": ["Money requests from a contact who cannot take a call", "Codes you did not request", "Links promising prizes or refunds"],
     "actions": ["Paste the message into the message scanner for a rule-based check.", "Block and report the sender in the app."]},

    {"slug": "strong-passwords-and-mfa", "category": "passwords", "minutes": 5, "title": "Strong passwords and multi-factor authentication",
     "summary": "Long, unique passphrases and MFA protect you even when a site is breached.",
     "intro": "When one site leaks passwords, attackers try the same login everywhere else. Unique passwords stop that chain.",
     "sections": [
         ("Make passwords that hold up", ["Length beats cleverness. A passphrase of four or more unrelated words is strong and easy to remember.", "Use a different one for every account. A password manager remembers them for you.", "Do not use names, birthdays or keyboard patterns."]),
         ("Turn on MFA", ["MFA asks for a second proof, such as an app code, so a stolen password alone is not enough.", "Prefer an authenticator app or security key over SMS codes where possible."]),
         ("When to change a password", ["Straight away if you entered it on a doubtful site, or if a service reports a breach."]),
     ],
     "flags": [], "actions": ["Turn on MFA for email and banking first.", "Set up a password manager.", "Change any password you have reused."]},

    {"slug": "social-engineering", "category": "social", "minutes": 4, "title": "Social engineering: attacks on people, not computers",
     "summary": "How attackers use trust, urgency and authority to get you to help them.",
     "intro": "Social engineering exploits normal human behaviour such as wanting to be helpful, to obey authority or to avoid trouble.",
     "sections": [
         ("Common approaches", ["Pretending to be IT support, a manager, a bank or a courier.", "Creating an emergency so you skip your usual checks.", "Building small trust first, then asking for something bigger."]),
         ("How to defend", ["Verify through a second channel you already trust.", "It is fine to say no, hang up and call back on a known number.", "Agree rules in your team, for example that passwords and codes are never shared and payment changes need a second approval."]),
     ],
     "flags": ["Authority plus urgency plus secrecy", "A request that bypasses normal process", "Someone you cannot verify asking for access"],
     "actions": ["Pause and verify.", "Tell your IT or security contact about the attempt, even if you did not fall for it."]},

    {"slug": "suspicious-attachments", "category": "practical", "minutes": 4, "title": "Handling suspicious attachments",
     "summary": "What to do before you open a file you were not expecting.",
     "intro": "Documents can carry harmful macros, links or scripts. The file type is not a guarantee: a PDF or Office document can still be risky.",
     "sections": [
         ("Before you open", ["Confirm with the sender through another channel that they sent it.", "Be extra careful with invoices, delivery notes and CVs you did not ask for.", "Never enable macros or editing because a document asks you to."]),
         ("Using the file scanner", ["The scanner shows the file's type, size and SHA-256 fingerprint and checks its text for risky patterns. A result of inconclusive means the checks found nothing, not that the file is safe.", "Antivirus signature matching only runs if ClamAV is installed on the server."]),
     ],
     "flags": ["Unexpected invoices or payment documents", "A document that asks you to enable macros", "Archives or executables sent by someone you do not know"],
     "actions": ["Do not open the file until the sender is confirmed.", "Delete it and tell your IT contact if you cannot verify it."]},

    {"slug": "if-you-were-scammed", "category": "practical", "minutes": 4, "title": "If you think you were scammed: the first hour",
     "summary": "Fast, calm steps that limit loss and help recovery.",
     "intro": "Speed matters, and so does not blaming yourself. These scams are designed to work on careful people.",
     "sections": [
         ("Do these first", ["Contact your bank or mobile-money provider through its official channel and ask to block or reverse the transaction.", "Change the password of any account you entered on a doubtful site, then any other account that uses the same password.", "Turn on MFA where it is not yet on."]),
         ("Then record it", ["Keep screenshots, numbers, links and transaction messages.", "Record an incident in SalamaNet so you have a dated timeline.", "Report the scam to the platform and to the relevant authorities in your country. In Kenya this includes the National KE-CIRT/CC and the DCI."]),
     ],
     "flags": [], "actions": ["Block the contact.", "Warn people who might receive the same message."]},
]
ARTICLES += [
    {"slug": "identity-theft", "category": "identity", "minutes": 5, "title": "Identity theft: how it happens and how to protect yourself",
     "summary": "Your ID number, phone number and personal details are valuable. Learn how criminals use them.",
     "intro": "Identity theft means someone uses your personal details to pretend to be you, for example to take a loan, register a SIM card, or open an account. It often starts with a small piece of information that you shared without a second thought.",
     "sections": [
         ("How criminals get your details", ["Phishing messages and fake websites that ask you to 'verify' your details.", "Photos of your ID card or documents sent to strangers, including fake employers and fake scholarship offices.", "Details posted on social media, such as your full name, birthday and phone number.", "Lost or stolen phones and documents."]),
         ("What they do with it", ["Take out loans or mobile loans in your name.", "Register a SIM card and then reset your accounts.", "Open accounts, or contact your friends and family pretending to be you."]),
         ("Protect yourself", ["Share your ID number and documents only with organisations you have verified yourself.", "Write 'for [purpose] only, [date]' across any ID copy you must hand over.", "Use a lock on your phone and turn on multi-factor authentication on your email and mobile money.", "Check your credit and mobile-loan records now and then for loans you did not take."]),
     ],
     "flags": ["Someone asks for a photo of your ID before any real interview or contract", "A 'verification' link that asks for your full details", "Loan or SIM messages for things you did not request"],
     "actions": ["Report lost or misused documents to the issuer and the police.", "Tell your mobile provider and bank straight away if you suspect misuse.", "Change the passwords for your email and mobile-money accounts."]},
    {"slug": "safe-browsing", "category": "privacy", "minutes": 4, "title": "Safe browsing habits that actually work",
     "summary": "A few habits make most dangerous websites easy to avoid.",
     "intro": "Most people are caught not by clever technology but by a convincing page at a busy moment. These habits make you harder to catch.",
     "sections": [
         ("Before you click", ["Check the website name, not just the logo. Real organisations use their own domain.", "Be careful with links in messages. Open the site yourself instead.", "Be suspicious of pop-ups that say your device is infected."]),
         ("While you browse", ["Only enter passwords on sites you reached yourself.", "Download apps only from your phone's official app store.", "Keep your browser and phone updated."]),
         ("Public Wi-Fi", ["Avoid banking or mobile-money on open Wi-Fi. Use mobile data for those.", "Turn off automatic connection to open networks."]),
     ],
     "flags": ["A pop-up claiming a virus or a prize", "A page that looks right but has an odd website name", "A request to install an app from a link"],
     "actions": ["Use the URL scanner for any link you are unsure of.", "Use a password manager so it will not fill in details on a fake site."]},
    {"slug": "digital-privacy", "category": "privacy", "minutes": 5, "title": "Digital privacy: controlling what others can learn about you",
     "summary": "Less public information means fewer ways for scammers to sound convincing.",
     "intro": "Scammers study you before they contact you. The more they know, such as your employer, family names or recent purchases, the more believable they sound.",
     "sections": [
         ("Reduce what is public", ["Set social media profiles to friends only and review old posts.", "Avoid posting travel plans, new jobs, ID cards, tickets and boarding passes.", "Use different email addresses for important accounts and for sign-ups."]),
         ("Control what apps can see", ["Check app permissions for location, contacts and microphone, and turn off what an app does not need.", "Delete apps you no longer use."]),
         ("Messaging and sharing", ["Do not forward private documents on group chats.", "Remove personal details such as phone numbers from photos and screenshots before sharing."]),
     ],
     "flags": ["An app asking for permissions it clearly does not need", "Questions from a stranger that are very specific to your life"],
     "actions": ["Spend ten minutes today checking the privacy settings of your most-used app.", "Search for your own name and see what is public."]},
    {"slug": "responsible-ai-security", "category": "responsible-ai", "minutes": 5, "title": "Using AI and security tools responsibly",
     "summary": "Security tools and AI can help you, but they can be wrong. Here is how to use them well.",
     "intro": "SalamaNet AI, like any automated tool, gives guidance, not certainty. Knowing what a tool can and cannot do is part of staying safe.",
     "sections": [
         ("What automated tools can do", ["Spot patterns that are common in scams, quickly and at any hour.", "Explain why something looks suspicious so you can judge for yourself."]),
         ("What they cannot do", ["Prove that something is safe. A clean result only means nothing known was found.", "Know the context: a message may be genuine even when it looks suspicious.", "Replace checking with the real organisation through a number or site you trust."]),
         ("Using AI tools wisely", ["Do not paste passwords, PINs, one-time codes or private documents into any online tool.", "Be careful with AI-generated messages and voices: scammers use them to sound like people you know.", "Treat a score as a prompt to look closer, not as a verdict."]),
     ],
     "flags": ["A voice or video message asking for money in an emergency", "Perfectly written messages from a supposed official that still ask for secret codes"],
     "actions": ["Agree a family code word for emergencies.", "Verify urgent money requests with a call to a number you already have."]},
]
ARTICLE_MAP = {a["slug"]: a for a in ARTICLES}

QUICK_TIPS = [
    ("Check the sender", "Verify unexpected requests through a separate, trusted communication channel."),
    ("Inspect links", "Check the actual domain before entering credentials. Be cautious with shortened links."),
    ("Use unique passwords", "Use a password manager and enable multi-factor authentication where available."),
    ("Pause before acting", "Urgency, threats and unexpected prizes are common social-engineering tactics."),
    ("Keep software updated", "Install security updates for your browser, operating system and applications."),
]
