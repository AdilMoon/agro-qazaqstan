export type Workspace={id:string;name:string;role:string;personal?:boolean};
export type Member={user_id:string;name:string;email:string;role:string};
export type Season={id:string;code:string;field_id:string;year:number;crop:string;variety:string;area_ha:string;sowing_date:string|null;harvest_date:string|null;harvest_t:string|null;yield_t_ha:number|null;notes:string;status:string;revision:number;same_crop_as_previous_year?:boolean};
export type FarmField={id:string;name:string;layer_id:string;layer_name:string;region:string;area_ha:number;geometry:GeoJSON.Geometry;demo:boolean;can_edit:boolean;season:Season|null};
export type Work={id:string;code:string;season_id:string;kind:string;title:string;planned_date:string;completed_on:string|null;assignee_id:string|null;status:string;cost_kzt:string;quantity:string|null;unit:string|null;notes:string;revision:number};
export type Summary={year:number;seasons:number;crops:{crop:string;fields:number;registered_area_ha:string}[];harvest_t:string;harvested_area_ha:string;weighted_yield_t_ha:number|null;completed_work_cost_kzt:string;pending_work_cost_kzt:string};
export type Timeline={items:{analysis_id:string;code:string;date:string;mean:number;valid_pixels:number;low_percent:number}[];total:number};
export type PageResult<T>={items:T[];total:number;offset:number;limit:number};
