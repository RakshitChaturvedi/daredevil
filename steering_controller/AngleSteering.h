#pragma once
#include "../safety_supervisor/Supervisor.h"

namespace lateral {

struct AngleFeedback {
  int tenths = 0;
  Ms readAt = -1;
  bool homed = false;
};

// Fixture-only controller. These inputs must come from the fixture and encoder
// when a hardware adapter is available. Phone orientation is a different signal.
class AngleSteering {
  unsigned lastId = 0;
  int target = 0;
  int direction = 0;
  Ms deadline = 0;
  bool stopFinished = false;
  bool pending = false;
  bool turning = false;

  static bool fresh(Ms now, const AngleFeedback& feedback) {
    return feedback.homed && feedback.readAt >= 0 && now >= feedback.readAt
        && now - feedback.readAt <= 100 && std::abs(feedback.tenths) <= 450;
  }

public:
  bool request(unsigned id, int turnTenths, Ms now, const AngleFeedback& feedback) {
    if (pending || id <= lastId || turnTenths < -300 || turnTenths > 300
        || std::abs(turnTenths) < 30 || !fresh(now, feedback)) return false;
    const int requestedAngle = feedback.tenths + turnTenths;
    if (std::abs(requestedAngle) > 400) return false;
    lastId = id;
    target = requestedAngle;
    direction = turnTenths < 0 ? -1 : 1;
    deadline = now + 1600;
    stopFinished = false;
    turning = false;
    pending = true;
    return true;
  }

  // A successful speech completion is separate from the physical stop input.
  void markStopSpoken(unsigned id) {
    if (pending && id == lastId) stopFinished = true;
  }

  Permit update(Ms now, const AngleFeedback& feedback, Permit obstaclePermit,
                bool fixtureClosed, bool operatorStopped) {
    if (!pending) return {};
    if (!fixtureClosed || now >= deadline || !fresh(now, feedback)) {
      pending = false;
      return {0, 0, "angle_interlock"};
    }
    if (turning && !operatorStopped) {
      pending = false;
      return {0, 0, "operator_moved"};
    }
    if (!stopFinished || !operatorStopped) return {0, 0, "waiting_for_stop"};
    const int error = direction * (target - feedback.tenths);
    if (error <= 20) {
      pending = false;
      return {0, 0, error < -20 ? "overshoot" : "angle_reached"};
    }
    const int allowed = direction * obstaclePermit.at(now);
    if (allowed <= 0) {
      pending = false;
      return {0, 0, "lost_obstacle_permit"};
    }
    const int duty = direction * std::min({allowed, 36, std::max(10, error/5)});
    turning = true;
    return {duty, std::min({obstaclePermit.until, deadline, feedback.readAt + 100}),
            "angle_permit"};
  }
};

}
