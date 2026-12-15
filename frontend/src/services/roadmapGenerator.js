const CATEGORY_LABELS = {
  saas: 'SaaS or web application',
  mobile_app: 'mobile app',
  marketplace: 'marketplace',
  ecommerce: 'e-commerce business',
  local_service: 'local service business',
  consulting: 'consulting or professional service',
  other: 'other business',
}

const OFFERING_TASKS = {
  saas: {
    title: 'Shape the smallest useful software offer',
    instructions: 'Sketch the core customer journey and test a clickable mock-up or manual prototype before committing to a full build. A technical MVP is optional until customer evidence supports it.',
    skills: ['Product discovery', 'No-code prototyping or design'],
    metric: 'Target customers who can complete the core workflow in a test',
    hours: 8,
  },
  mobile_app: {
    title: 'Test the mobile customer journey',
    instructions: 'Prototype the most important mobile workflow and test it with target users. A landing page, clickable prototype, or concierge test can validate demand before app development.',
    skills: ['Product discovery', 'Mobile UX or prototyping'],
    metric: 'Target users completing the primary workflow in a test',
    hours: 10,
  },
  marketplace: {
    title: 'Run a small two-sided matching test',
    instructions: 'Recruit a small group of buyers and providers and match them manually. Validate supply and demand on both sides before investing in marketplace software.',
    skills: ['Customer research', 'Community or operations'],
    metric: 'Successful manual matches and repeat interest on both sides',
    hours: 10,
  },
  ecommerce: {
    title: 'Prepare a small initial product offer',
    instructions: 'Confirm product availability, supplier terms, fulfillment, and returns. Test a limited catalogue or pre-order only where local rules and supplier commitments allow.',
    skills: ['Sourcing', 'Fulfillment and customer support'],
    metric: 'Orders fulfilled successfully and customer feedback recorded',
    hours: 10,
  },
  local_service: {
    title: 'Package a first local service offer',
    instructions: 'Define a clear service scope, service area, delivery process, and customer communication. Start with a manual booking process instead of building software.',
    skills: ['Service delivery', 'Local customer support'],
    metric: 'Pilot customers served and feedback captured',
    hours: 6,
  },
  consulting: {
    title: 'Package a focused consulting offer',
    instructions: 'Define the client problem, engagement scope, deliverables, boundaries, and a simple proposal. Start with direct conversations and a manual delivery process.',
    skills: ['Subject-matter expertise', 'Client communication'],
    metric: 'Qualified conversations and pilot engagements completed',
    hours: 6,
  },
  other: {
    title: 'Create a small testable first offer',
    instructions: 'Describe the smallest safe, useful offer you can deliver to a real customer. Use a manual service, sample, or prototype if that is more appropriate than software.',
    skills: ['Customer discovery', 'Offer delivery'],
    metric: 'Target customers who try the offer and share feedback',
    hours: 8,
  },
}

const T = {
  describeProblem: {
    title: 'Describe the customer problem',
    instructions: 'Write down who has the problem, when it occurs, and what they do today. Treat this as a hypothesis until customers confirm it.',
    skills: ['Customer discovery'],
    metric: 'Problem statement written and riskiest assumptions listed',
    hours: 3,
  },
  riskiestAssumptions: {
    title: 'List the riskiest assumptions',
    instructions: 'Write the three assumptions that would sink the idea if wrong (for example: customers have this problem often, they will pay, you can reach them). Decide how you will test each cheaply.',
    skills: ['Critical thinking'],
    metric: 'Each risky assumption paired with a small test',
    hours: 2,
  },
  interviews: {
    title: 'Talk to target customers',
    instructions: 'Invite a small, relevant group to discuss their current workflow. Ask about recent behavior, alternatives, and costs rather than pitching an untested solution.',
    skills: ['Interviewing', 'Listening'],
    metric: 'Customer conversations and repeated pain points documented',
    hours: 8,
  },
  segment: {
    title: 'Choose a first customer segment',
    instructions: 'From your conversations, pick the group with the most urgent problem and the easiest access. Write a one-paragraph profile using what they actually said.',
    skills: ['Analysis'],
    metric: 'Segment profile backed by interview notes',
    hours: 2,
  },
  competitors: {
    title: 'Map alternatives and competitors',
    instructions: 'List the alternatives customers already use, including doing nothing. Compare observable offers and pricing; do not assume competitors are direct equivalents.',
    skills: ['Desk research'],
    metric: 'Alternatives reviewed and customer preferences noted',
    hours: 4,
  },
  positioning: {
    title: 'Write your positioning',
    instructions: 'In two sentences, state who it is for, the problem it solves, and why customers would choose it over the alternatives you mapped. Check it against interview notes.',
    skills: ['Messaging'],
    metric: 'Positioning statement tested with at least a few target customers',
    hours: 2,
  },
  pricing: {
    title: 'Define the first offer and pricing hypothesis',
    instructions: 'Write a short offer for one customer segment and a price hypothesis. Validate willingness to pay through conversations or a small test; do not treat the first price as market evidence.',
    skills: ['Offer design', 'Customer conversations'],
    metric: 'Offer responses and price objections recorded',
    hours: 4,
  },
  costs: {
    title: 'List startup costs and a spending limit',
    instructions: 'Use quotes or known supplier costs where available. Mark unknown costs for follow-up instead of filling gaps with invented estimates.',
    skills: ['Basic bookkeeping'],
    metric: 'Known one-time and monthly costs separated from open questions',
    hours: 3,
    tool: { label: 'Financial planner', href: '/app/financial-planner' },
  },
  runway: {
    title: 'Review cash runway before committing',
    instructions: 'Compare available cash with expected monthly inflows and outflows. Revisit the plan before taking on recurring costs or paid acquisition.',
    skills: ['Cash-flow planning'],
    metric: 'Runway reviewed against the next decision or launch date',
    hours: 2,
    tool: { label: 'Runway calculator', href: '/app/runway' },
  },
  mvpScope: {
    title: 'Write the MVP scope',
    instructions: 'List the must-have capabilities for the first customer outcome and explicitly park everything else. Each must-have should trace back to something customers said.',
    skills: ['Product scoping'],
    metric: 'Must-have list agreed and nice-to-haves parked',
    hours: 3,
  },
  architecture: {
    title: 'Choose your tools and architecture',
    instructions: 'Use the architecture section of this roadmap as a starting point. Prefer the simplest setup that delivers the MVP scope; confirm costs and limits of each tool before committing.',
    skills: ['Technical or operational planning'],
    metric: 'Chosen tools documented with their monthly costs',
    hours: 4,
  },
  pilotInvite: {
    title: 'Invite a small pilot group',
    instructions: 'Set a clear scope and timebox for a low-risk pilot. Agree what feedback you need and how you will record it.',
    skills: ['Customer support', 'Operations'],
    metric: 'Pilot participants onboarded and outcomes recorded',
    hours: 6,
  },
  pilotReview: {
    title: 'Review pilot feedback and blockers',
    instructions: 'Group feedback into observed outcomes, unresolved problems, and assumptions that still need testing. Decide what to improve before a broader launch.',
    skills: ['Analysis', 'Customer follow-up'],
    metric: 'Pilot learnings and next decision documented',
    hours: 4,
  },
  channel: {
    title: 'Choose one customer acquisition experiment',
    instructions: 'Select a low-cost channel customers already use, such as direct outreach, referrals, a local partnership, or useful content. Set a small test and a stop/review point.',
    skills: ['Customer communication', 'Experiment tracking'],
    metric: 'Responses, signups, enquiries, or orders from the chosen channel',
    hours: 5,
  },
  message: {
    title: 'Prepare launch messaging',
    instructions: 'Turn your positioning into a short landing page, post, or pitch. Use customer language from interviews; avoid claims you cannot support.',
    skills: ['Copywriting'],
    metric: 'Messaging reviewed by a few target customers',
    hours: 3,
  },
  launch: {
    title: 'Launch the offer and track actual results',
    instructions: 'Make the offer available to the intended audience. Record actual enquiries, signups, customers, revenue, and costs; do not substitute targets for observed results.',
    skills: ['Delivery', 'Record keeping'],
    metric: 'Actual customer and financial outcomes recorded',
    hours: 5,
    tool: { label: 'Valuation tool', href: '/valuation' },
  },
  review: {
    title: 'Review outcomes and update the next plan',
    instructions: 'Compare observed customer and financial results with your assumptions. Choose whether to continue, adjust the offer, or test a different customer problem.',
    skills: ['Decision making'],
    metric: 'Next experiment and its success measure written down',
    hours: 2,
    tool: { label: 'Reports', href: '/app/reports' },
  },
  retention: {
    title: 'Measure repeat use and referrals',
    instructions: 'Track whether early customers come back, renew, or refer others. Repeat behavior is stronger evidence than first-time signups.',
    skills: ['Basic analytics'],
    metric: 'Repeat-use and referral counts recorded from real customers',
    hours: 3,
  },
}

const COMMON_PHASES = [
  { id: 'validation', name: 'Idea validation', milestone: 'Riskiest assumptions identified with a plan to test them', tasks: [T.describeProblem, T.riskiestAssumptions] },
  { id: 'customer-research', name: 'Customer research', milestone: 'Evidence that the problem matters to a specific customer group', tasks: [T.interviews, T.segment] },
  { id: 'competitor-analysis', name: 'Competitor analysis', milestone: 'Clear view of the alternatives and why customers would switch', tasks: [T.competitors, T.positioning] },
  { id: 'business-model', name: 'Business model and finances', milestone: 'A testable offer, price hypothesis and spending limit', tasks: [T.pricing, T.costs, T.runway] },
  { id: 'initial-offer', name: 'MVP planning', milestone: 'A small, deliverable first offer with an agreed scope', tasks: [T.mvpScope] },
  { id: 'technology', name: 'Technology and architecture', milestone: 'Tools and architecture chosen for the MVP', tasks: [T.architecture] },
  { id: 'pilot', name: 'Development milestones', milestone: 'MVP built and tested with a small pilot group', tasks: [T.pilotInvite, T.pilotReview] },
  { id: 'marketing', name: 'Marketing strategy', milestone: 'One acquisition channel and message ready to test', tasks: [T.message, T.channel] },
  { id: 'launch', name: 'Launch plan', milestone: 'A measured launch with a clear way to hear from customers', tasks: [T.launch] },
  { id: 'review', name: 'Early growth', milestone: 'A documented decision on what to grow, fix or stop', tasks: [T.retention, T.review] },
]

const TECH_CATEGORIES = new Set(['saas', 'mobile_app', 'marketplace', 'ecommerce'])

/**
 * Suggested architecture. Technical products get software layers; service
 * businesses get an operational architecture. Tool names are common examples,
 * not endorsements, and a non-technical founder is steered to no-code or
 * hosted options first.
 */
export function buildArchitecture(category, background) {
  const nonTechnical = background === 'non_technical'
  if (!TECH_CATEGORIES.has(category)) {
    return {
      type: 'operational',
      title: 'Operational architecture',
      summary: 'A service business can launch without custom software. Connect a few reliable tools and keep records from day one.',
      components: [
        { layer: 'Customer acquisition', recommendation: 'Referrals, direct outreach, a simple profile or one-page site', rationale: 'Where your first customers already look for help.' },
        { layer: 'Enquiries and booking', recommendation: 'Shared calendar with a booking link, or phone/WhatsApp with a written log', rationale: 'Manual booking is fine until volume makes it painful.' },
        { layer: 'Service delivery', recommendation: 'Written checklist or playbook for each service', rationale: 'Consistency matters more than tooling early on.' },
        { layer: 'Payments and invoicing', recommendation: 'A payment link or invoicing tool that suits local rules', rationale: 'Get paid reliably and keep a record of every transaction.' },
        { layer: 'Records and bookkeeping', recommendation: 'Spreadsheet or simple accounting app', rationale: 'Feeds the financial planner and runway tools with real numbers.' },
        { layer: 'Customer communication', recommendation: 'Email or messaging templates for confirmations and follow-ups', rationale: 'Saves time and makes feedback collection routine.' },
      ],
      stack: ['Calendar and booking link', 'Payment links / invoicing', 'Spreadsheet or accounting app', 'Messaging templates'],
      flow: ['Customer', 'Enquiry and booking', 'Service delivery', 'Payment', 'Records and follow-up'],
    }
  }
  const frontends = {
    saas: nonTechnical ? 'No-code web app builder (for example Bubble or Softr)' : 'React single-page app built with Vite',
    mobile_app: nonTechnical ? 'No-code mobile builder (for example Glide or FlutterFlow), or a mobile-friendly web app first' : 'React Native or Flutter app; consider a mobile web prototype first',
    marketplace: nonTechnical ? 'Marketplace template or no-code builder' : 'React web app with separate buyer and provider views',
    ecommerce: 'Hosted store platform (for example Shopify or WooCommerce) before any custom build',
  }
  const backends = nonTechnical || category === 'ecommerce'
    ? 'Provided by the no-code or hosted platform; add automation tools only when needed'
    : 'Python FastAPI or Node.js API service'
  return {
    type: 'technical',
    title: 'Technical architecture',
    summary: nonTechnical
      ? 'As a non-technical founder, start with no-code or hosted tools and bring in a developer only once customers have validated the core workflow.'
      : 'A conventional, well-documented stack keeps the MVP simple to build, deploy and hand over.',
    components: [
      { layer: 'Frontend', recommendation: frontends[category], rationale: 'What customers see and use.' },
      { layer: 'Backend', recommendation: backends, rationale: 'Business logic, validation and integrations.' },
      { layer: 'Database', recommendation: nonTechnical ? 'Built-in platform database or Airtable' : 'PostgreSQL (hosted), with automated backups', rationale: 'Durable, owner-scoped customer data.' },
      { layer: 'API structure', recommendation: nonTechnical ? 'Platform integrations and webhooks' : 'REST endpoints grouped by resource, versioned, with input validation', rationale: 'Predictable contracts between frontend and backend.' },
      { layer: 'Authentication', recommendation: nonTechnical ? 'Platform user accounts' : 'Email + password with hashed passwords and secure session cookies, or a managed auth provider', rationale: 'Protects each customer’s data; never store plain-text passwords.' },
      { layer: 'Hosting and deployment', recommendation: nonTechnical ? 'Managed by the platform' : 'Static frontend on a CDN host; API on a managed platform; secrets in environment variables', rationale: 'HTTPS, automatic deploys and minimal server maintenance.' },
    ],
    stack: nonTechnical
      ? ['No-code builder', 'Built-in database', 'Payment integration', 'Analytics']
      : category === 'ecommerce'
        ? ['Hosted store platform', 'Payment gateway', 'Shipping integration', 'Analytics']
        : ['React + Vite', 'FastAPI or Node.js', 'PostgreSQL', 'Managed hosting with HTTPS', 'Error monitoring'],
    flow: ['User', 'Frontend', 'API', 'Database', 'Hosting and monitoring'],
  }
}

const CATEGORY_CONTEXT = {
  saas: 'Validate the core workflow with a prototype or manual test before committing to software development.',
  mobile_app: 'Use interviews and a clickable prototype before investing in a full mobile application.',
  marketplace: 'Test supply and demand separately; a manual matching service is a valid first experiment.',
  ecommerce: 'Confirm suppliers, fulfillment, returns, and product economics before expanding inventory.',
  local_service: 'A service can launch with manual bookings; no website or app is required to validate it.',
  consulting: 'A clear service offer and direct customer conversations can be the first product; software is optional.',
  other: 'Choose the smallest safe offer customers can try; software is optional.',
}

const STAGE_GUIDANCE = {
  idea: 'Begin with the customer problem and test the riskiest assumptions before spending on a solution.',
  validation: 'Prioritize gaps in customer evidence; revisit any research task that is not supported by recorded conversations.',
  mvp: 'Review the customer evidence before expanding the first offer. A technical MVP is not required for service businesses.',
  launched: 'Use actual customer, delivery, and cost data to refine the offer; do not treat launch activity as proof of demand.',
  growing: 'Focus on repeatable customer outcomes and unit costs before increasing fixed spending or adding new channels.',
}

function addDays(date, days) {
  const result = new Date(date)
  result.setDate(result.getDate() + days)
  return result.toISOString().slice(0, 10)
}

function formatCategory(category) {
  return CATEGORY_LABELS[category] ?? CATEGORY_LABELS.other
}

export function generateRoadmap(input, now = new Date()) {
  const idea = String(input.idea ?? '').trim()
  if (idea.length < 20) {
    throw new RangeError('Describe your idea in at least 20 characters so the plan has useful context.')
  }
  if (!CATEGORY_LABELS[input.category]) {
    throw new RangeError('Choose a business category to tailor the roadmap.')
  }
  if (!['idea', 'validation', 'mvp', 'launched', 'growing'].includes(input.stage)) {
    throw new RangeError('Choose your current stage.')
  }
  const hoursPerWeek = Number(input.hoursPerWeek)
  if (!Number.isFinite(hoursPerWeek) || hoursPerWeek < 1 || hoursPerWeek > 80) {
    throw new RangeError('Available time must be between 1 and 80 hours per week.')
  }
  const budget = input.budgetInr === '' || input.budgetInr == null ? null : Number(input.budgetInr)
  if (budget !== null && (!Number.isFinite(budget) || budget < 0)) {
    throw new RangeError('Starting budget must be a non-negative INR amount.')
  }

  const background = input.background || ''
  if (!['', 'technical', 'non_technical'].includes(background)) {
    throw new RangeError('Choose a technical or non-technical background, or leave it blank.')
  }
  const offering = OFFERING_TASKS[input.category]
  const isOperating = input.stage === 'launched' || input.stage === 'growing'
  const phaseTemplates = COMMON_PHASES.map((phase) => {
    if (isOperating && phase.id === 'marketing') {
      return {
        ...phase,
        tasks: [
          {
            title: 'Review current customer-acquisition channels',
            instructions: 'Use actual enquiries, signups, orders, and costs to identify which channels are worth another small test. Separate measured results from assumptions.',
            skills: ['Customer communication', 'Basic tracking'],
            metric: 'Actual acquisition outcomes and channel costs recorded',
            hours: 4,
          },
          {
            title: 'Run one focused growth experiment',
            instructions: 'Choose a single low-risk experiment based on customer feedback and available cash. Set a small budget or time limit and a clear point to stop or review.',
            skills: ['Experiment design', 'Cash-flow awareness'],
            metric: 'Experiment result compared with its stated success measure',
            hours: 5,
          },
        ],
      }
    }
    return (
    phase.id === 'initial-offer'
      ? {
          ...phase,
          tasks: [...phase.tasks, {
            ...offering,
            priority: 'high',
            completionCriteria: 'A target customer has tried the offer or a realistic test version, and feedback is recorded.',
          }],
        }
      : phase
    )
  })

  let elapsedHours = 0
  let previousTaskId = null
  const phases = phaseTemplates.map((phase, phaseIndex) => {
    const tasks = phase.tasks.map((template, taskIndex) => {
      const taskId = `${phase.id}-${taskIndex + 1}`
      const task = {
        id: taskId,
        title: template.title,
        description: template.instructions,
        instructions: template.instructions,
        estimatedHours: template.hours,
        targetDate: addDays(now, Math.max(1, Math.ceil(((elapsedHours + template.hours) / hoursPerWeek) * 7))),
        startDate: addDays(now, Math.max(0, Math.floor((elapsedHours / hoursPerWeek) * 7))),
        dependencies: previousTaskId ? [previousTaskId] : [],
        priority: template.priority ?? (phaseIndex < 3 ? 'high' : 'medium'),
        requiredSkills: template.skills,
        costEstimateInr: null,
        costNote: 'Not estimated: enter a cost only when supported by a quote or your own budget assumption.',
        completionCriteria: template.completionCriteria ?? template.metric,
        successMetric: template.metric,
        status: 'not_started',
        tool: template.tool ?? null,
      }
      elapsedHours += template.hours
      previousTaskId = taskId
      return task
    })
    return {
      id: phase.id,
      name: phase.name,
      milestone: phase.milestone,
      startDate: tasks[0]?.startDate ?? addDays(now, Math.ceil((elapsedHours / hoursPerWeek) * 7)),
      targetDate: tasks.at(-1)?.targetDate ?? addDays(now, Math.ceil((elapsedHours / hoursPerWeek) * 7)),
      tasks,
    }
  })

  const totalWeeks = Math.max(1, Math.ceil(elapsedHours / hoursPerWeek))
  const normalizedStage = input.stage
  const customer = String(input.targetCustomers ?? '').trim()
  const geography = String(input.geography ?? '').trim()
  const launchPreference = String(input.launchTimeline ?? '').trim()
  const founderSkills = String(input.skills ?? '').trim()
  const teamSize = input.teamSize === '' || input.teamSize == null ? null : Number(input.teamSize)
  if (teamSize !== null && (!Number.isInteger(teamSize) || teamSize < 1 || teamSize > 1000)) {
    throw new RangeError('Team size must be a whole number from 1 to 1,000.')
  }
  const resourceGuidance = budget === null
    ? 'No starting budget was supplied. Keep early tests small and do not commit to recurring spending until you have a verified quote.'
    : `You entered ₹${budget.toLocaleString('en-IN')} as the starting budget. Treat it as your planning limit, not a verified balance; check real local costs before committing.`
  const risks = [
    'Customer demand, willingness to pay, and competitor behavior are unverified until you collect evidence.',
    'Task effort and target dates are estimates based on the weekly hours you entered; delays, dependencies, and team availability can change them.',
    'Task costs are unknown because no local supplier quotes, wage rates, or actual spending data were provided.',
  ]
  if (input.category === 'marketplace') {
    risks.push('Marketplace adoption depends on attracting and serving both customer and provider groups; one-sided interest is not proof of a viable marketplace.')
  }
  if (input.category === 'ecommerce') {
    risks.push('Supplier availability, inventory needs, fulfillment, returns, and applicable product rules need local verification.')
  }
  if (input.category === 'local_service') {
    risks.push('Service capacity, travel time, local permissions, and delivery costs need validation in the selected service area.')
  }
  const assumptions = [
    `This is a deterministic template for a ${formatCategory(input.category)}, not an AI-generated or market-verified plan.`,
    customer ? `Target customers are your description: "${customer}".` : 'Target customers were not specified; clarify the audience before customer research.',
    geography ? `Geography is user-provided: ${geography}.` : 'No target geography was provided; local rules, costs, and channels are not assumed.',
    budget === null ? 'No starting budget was provided; task costs are intentionally left blank.' : `Starting budget is your user-entered assumption of ₹${budget.toLocaleString('en-IN')}.`,
    `Timeline uses a planning assumption of ${hoursPerWeek} hours per week; about ${totalWeeks} weeks of effort is estimated. Dates are planning estimates, not promises.`,
    launchPreference ? `Preferred launch timeline is your goal: ${launchPreference}; compare it with the task dates and adjust the plan.` : 'No preferred launch timeline was supplied.',
    `Current stage "${normalizedStage}" informs the advice, but no tasks are marked complete because the plan cannot verify work already done.`,
    founderSkills ? `Skills you listed: ${founderSkills}. Use them when assigning work; the plan does not assume the skills are verified or assigned.` : 'No existing team skills were provided; assign tasks based on actual experience and availability.',
    teamSize !== null ? `Team size of ${teamSize} is user-provided; assignees are not assigned automatically.` : 'Team size was not supplied; assign work based on actual availability.',
    'No market size, revenue, customer count, or financial result is predicted.',
  ]

  return {
    title: idea.length > 72 ? `${idea.slice(0, 69).trimEnd()}…` : idea,
    category: input.category,
    categoryLabel: formatCategory(input.category),
    businessModel: String(input.businessModel ?? '').trim() || 'Not specified',
    stage: normalizedStage,
    teamSize,
    founderSkills,
    totalEstimatedHours: elapsedHours,
    totalEstimatedWeeks: totalWeeks,
    targetDate: addDays(now, Math.ceil((elapsedHours / hoursPerWeek) * 7)),
    tasks: phases.flatMap((phase) => phase.tasks),
    phases,
    milestones: phases.map(({ id, name, milestone, targetDate }) => ({
      id: `milestone-${id}`,
      phaseId: id,
      name,
      description: milestone,
      targetDate,
      status: 'not_started',
    })),
    flow: phases.map(({ id, name, milestone }) => ({ id, name, milestone })),
    categoryGuidance: CATEGORY_CONTEXT[input.category],
    stageGuidance: STAGE_GUIDANCE[normalizedStage],
    assumptions,
    costDisclosure: 'Costs are deliberately left as user-entered assumptions. Get local supplier quotes or enter your own amounts before using the financial planner.',
    resourceGuidance,
    risks,
    background,
    architecture: buildArchitecture(input.category, background),
    industry: String(input.industry ?? '').trim(),
    generatedBy: 'deterministic-template',
    createdAt: new Date(now).toISOString(),
  }
}
