/*
The Linux test rig's walking player (ios/rig/): never in the iOS build, only
where the rig builds with -DD3_RIG_BOT. Included by game/Player.cpp and
d3xp/Player.cpp, each with its own game's types.

rig_bot <entity name>: the local player walks to the entity along the
level's AAS (the 48 unit one, the player's size), by its own usercmd only
(forward, turn, jump), so doors, lifts, triggers, monsters and the physics
treat it as a player; teleports and noclip aren't used. It prints, for the
rig to read:
  RIGBOT start <goal> from <origin>
  RIGBOT reached <goal> <msec>
  RIGBOT stuck <goal> at <origin> area <n> <msec>
  RIGBOT nopath <goal> from area <n> to area <n>
  RIGBOT noaas | RIGBOT noentity <goal>
and clears rig_bot when it ends.
*/
#ifndef __RIG_BOT_H__
#define __RIG_BOT_H__

#ifdef D3_RIG_BOT

static idCVar rig_bot( "rig_bot", "", CVAR_GAME, "rig only: an entity the player walks to along the level's AAS" );
static idCVar rig_botTimeout( "rig_botTimeout", "300", CVAR_GAME | CVAR_INTEGER, "rig only: seconds before the walk gives up" );

static struct rigBot_s {
	idStr	goal;
	int		startTime;
	int		checkTime;
	int		stuckTime;		// moving too little since then (0: moving)
	int		jumpUntil;
	int		strafe;
	idVec3	checkPos;
} rigBot;

static void RigBot_End( const char *what ) {
	gameLocal.Printf( "RIGBOT %s\n", what );
	rig_bot.SetString( "" );
	rigBot.goal = "";
}

// sets the usercmd's movement and view angles (deltaViewAngles: the player's,
// the view's offset from the usercmd's angles)
static void RigBot_Drive( usercmd_t &cmd, const idVec3 &origin, const idAngles &deltaViewAngles ) {
	const char *goal = rig_bot.GetString();
	if ( goal[0] == '\0' ) {
		rigBot.goal = "";
		return;
	}
	const int now = gameLocal.time;
	if ( rigBot.goal != goal ) {
		rigBot.goal = goal;
		rigBot.startTime = rigBot.checkTime = now;
		rigBot.stuckTime = rigBot.jumpUntil = rigBot.strafe = 0;
		rigBot.checkPos = origin;
		gameLocal.Printf( "RIGBOT start %s from %s\n", goal, origin.ToString( 0 ) );
	}
	idEntity *ent = gameLocal.FindEntity( goal );
	if ( ent == NULL ) {
		RigBot_End( va( "noentity %s", goal ) );
		return;
	}
	idAAS *aas = gameLocal.GetAAS( "aas48" );
	if ( aas == NULL || aas->GetSettings() == NULL ) {
		RigBot_End( "noaas" );
		return;
	}
	const idVec3 goalPos = ent->GetPhysics()->GetOrigin();
	const int elapsed = now - rigBot.startTime;
	idVec3 d = goalPos - origin;
	if ( d.ToVec2().LengthFast() < 48.0f && idMath::Fabs( d.z ) < 80.0f ) {
		RigBot_End( va( "reached %s %d", goal, elapsed ) );
		return;
	}
	const idBounds &bounds = aas->GetSettings()->boundingBoxes[0];
	const int area = aas->PointReachableAreaNum( origin, bounds, AREA_REACHABLE_WALK );
	idVec3 goalOrigin = goalPos;
	const int goalArea = aas->PointReachableAreaNum( goalOrigin, bounds, AREA_REACHABLE_WALK );
	if ( area == 0 || goalArea == 0 ) {
		RigBot_End( va( "nopath %s from area %d to area %d", goal, area, goalArea ) );
		return;
	}
	aas->PushPointIntoAreaNum( goalArea, goalOrigin );
	aasPath_t path;
	const int travelFlags = TFL_WALK | TFL_AIR;	// (as the monsters walk: idAI)
	idVec3 moveGoal = goalOrigin;
	int pathType = PATHTYPE_WALK;
	if ( area != goalArea ) {
		if ( !aas->WalkPathToGoal( path, area, origin, goalArea, goalOrigin, travelFlags ) ) {
			int tw = aas->TravelTimeToGoalArea( area, origin, goalArea, TFL_WALK );
			int ta = aas->TravelTimeToGoalArea( area, origin, goalArea, -1 & ~TFL_INVALID );
			RigBot_End( va( "nopath %s from area %d to area %d (travel %d %d)", goal, area, goalArea, tw, ta ) );
			return;
		}
		moveGoal = path.moveGoal;
		pathType = path.type;
	}

	// moving too little: jump and step aside for a moment; for long, give up
	if ( now - rigBot.checkTime >= 1000 ) {
		if ( ( origin - rigBot.checkPos ).LengthFast() < 24.0f ) {
			if ( rigBot.stuckTime == 0 ) {
				rigBot.stuckTime = rigBot.checkTime;
			}
			rigBot.jumpUntil = now + 300;
			rigBot.strafe = ( ( now / 1000 ) & 1 ) ? 127 : -127;
		} else {
			rigBot.stuckTime = 0;
			rigBot.strafe = 0;
		}
		rigBot.checkTime = now;
		rigBot.checkPos = origin;
	}
	if ( rigBot.stuckTime != 0 && now - rigBot.stuckTime > 15000 ) {
		RigBot_End( va( "stuck %s at %s area %d %d", goal, origin.ToString( 0 ), area, elapsed ) );
		return;
	}
	if ( elapsed > rig_botTimeout.GetInteger() * 1000 ) {
		RigBot_End( va( "stuck %s at %s area %d %d (timeout)", goal, origin.ToString( 0 ), area, elapsed ) );
		return;
	}

	idVec3 dir = moveGoal - origin;
	dir.z = 0.0f;
	const float yaw = dir.LengthSqr() > 1.0f ? dir.ToYaw() : ( goalPos - origin ).ToYaw();
	cmd.angles[YAW] = ANGLE2SHORT( yaw - deltaViewAngles[YAW] );
	cmd.angles[PITCH] = ANGLE2SHORT( -deltaViewAngles[PITCH] );
	cmd.angles[ROLL] = ANGLE2SHORT( -deltaViewAngles[ROLL] );
	cmd.forwardmove = 127;
	cmd.rightmove = rigBot.strafe;
	cmd.upmove = ( now < rigBot.jumpUntil || pathType == PATHTYPE_BARRIERJUMP || pathType == PATHTYPE_JUMP ) ? 127 : 0;
	cmd.buttons |= BUTTON_RUN;
}

#endif // D3_RIG_BOT

#endif // __RIG_BOT_H__
