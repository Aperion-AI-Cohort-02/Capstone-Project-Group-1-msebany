import { render, screen } from "@testing-library/react"
import { describe, expect, it } from "vitest"

import { STATUS_LOOK, StatusChip, type CriterionStatus } from "@/components/features/StatusChip"

describe("StatusChip", () => {
  it.each(Object.keys(STATUS_LOOK) as CriterionStatus[])(
    "shows text and an icon for %s, not color alone",
    (status) => {
      const { container } = render(<StatusChip status={status} />)
      expect(screen.getByText(STATUS_LOOK[status].label)).toBeInTheDocument()
      expect(container.querySelector("svg")).not.toBeNull()
    }
  )
})
